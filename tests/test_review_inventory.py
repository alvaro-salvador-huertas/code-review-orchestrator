import errno
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from case_evidence import snapshot_tree
from evals.compare_review_runs.fixtures import git_fixture, materials_for, write_review
import find_review_runs
from review_diff import json_bytes


PROJECT = Path(__file__).resolve().parents[1]
SOURCE = "src/informe final.py"
OTHER = "tests/informe final.py"
IMPACT = "El subtotal siempre empieza en cero."


class ReviewInventory(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.area = Path(area.name)
        self.root = self.area / "colección local"
        self.root.mkdir()

    def cli(self, *args, fmt="json"):
        return subprocess.run([sys.executable, "-B", PROJECT / "find_review_runs.py", "--root", self.root,
                               "--format", fmt, *args], cwd=self.area, text=True, capture_output=True, timeout=15)

    def collection(self):
        repo = self.area / "repo.git"
        first = {SOURCE: "subtotal = 1\n", OTHER: "flag = False\n"}
        second = {SOURCE: "subtotal = 0\n", OTHER: "flag = True\n"}
        commits = git_fixture(repo, [({}, None), (first, 1), (second, 2)])
        self.base, self.first, self.second = (commits[i] for i in (1, 2, 3))

        def save(label, files, parent_files, candidate, base, path, hits):
            data = materials_for({"files": files, "selected": [path]}, candidate, base, parent_files)
            write_review(self.root / label, data, hits)

        save("inicial", first, {}, self.first, self.base, SOURCE, [])
        save("cálculo", second, first, self.second, self.first, SOURCE, [(SOURCE, 1, IMPACT)])
        save("pruebas", second, first, self.second, self.first, OTHER,
             [(OTHER, 1, f"Contrastar el resultado con {SOURCE}.")])
        shutil.copytree(self.root / "pruebas", self.root / "copia")
        stopped = self.root / "detenida"
        write_review(stopped, None, [], incomplete=True)
        result = stopped / "resultado.json"
        data = json.loads(result.read_bytes())
        data.update(estado="interrumpida", diff_local={"base": self.first, "candidato": self.second})
        result.write_bytes(json_bytes(data))
        return repo

    def test_inventory_lists_locations_and_distinguishes_the_interrupted_attempt(self):
        self.collection()
        args = ("--inventory",)
        answer = self.cli(*args)
        self.assertEqual((answer.returncode, answer.stderr), (0, ""))
        result = json.loads(answer.stdout)
        self.assertEqual((result["estado"], result["sin_clasificar"], result["incidencias"]), ("completa", 0, []))
        rows = result["registros"]
        self.assertEqual([r["directorio"] for r in rows],
                         [str(self.root / name) for name in ("copia", "cálculo", "detenida", "inicial", "pruebas")])
        self.assertEqual(rows[0] | {"directorio": rows[-1]["directorio"]}, rows[-1])
        self.assertEqual(rows[2], {"directorio": str(self.root / "detenida"), "estado": "interrumpida",
                                   "commit_base": self.first, "commit_candidato": self.second,
                                   "archivos": None, "hallazgos": None, "origen_candidato": "diff_local"})
        self.assertEqual((rows[3]["archivos"], rows[3]["hallazgos"], rows[3]["origen_candidato"]),
                         ([SOURCE], 0, "materiales"))
        text = self.cli(*args, "--status", "interrumpida", fmt="text").stdout
        self.assertIn(f"Candidato {self.second} (diff_local)", text)
        self.assertIn("interrumpida · hallazgos: desconocido · selección: desconocida", text)
        original = self.cli("--candidate", self.second)
        self.assertEqual((original.returncode, original.stderr), (0, ""))
        expected = [r for r in rows if r["commit_candidato"] == self.second]
        self.assertEqual(json.loads(original.stdout)["registros"],
                         [{k: v for k, v in r.items() if k != "origen_candidato"} for r in expected])

    def test_exact_selection_and_status_feed_the_comparator(self):
        repo = self.collection()
        before = snapshot_tree(self.root)
        args = ("--inventory", "--selected-path", SOURCE)
        partial = self.cli(*args)
        result = json.loads(partial.stdout)
        self.assertEqual((partial.returncode, result["estado"], result["sin_clasificar"], result["incidencias"]),
                         (1, "incompleta", 1, []))
        self.assertIn("selección desconocida: 1", partial.stderr)
        answer = self.cli(*args, "--status", "informe_disponible")
        self.assertEqual((answer.returncode, answer.stderr), (0, ""))
        filtered = json.loads(answer.stdout)
        self.assertEqual((filtered["estado"], filtered["sin_clasificar"]), ("completa", 0))
        self.assertEqual(filtered["registros"], result["registros"])
        later, older = filtered["registros"]
        self.assertEqual([(r["directorio"], r["commit_candidato"], r["archivos"], r["hallazgos"])
                          for r in (older, later)], [
                              (str(self.root / "inicial"), self.first, [SOURCE], 0),
                              (str(self.root / "cálculo"), self.second, [SOURCE], 1)])
        pair = subprocess.run([sys.executable, "-B", PROJECT / "compare_review_runs.py", "--repo", repo,
                               "--anterior", older["directorio"], "--posterior", later["directorio"],
                               "--format", "json"], cwd=self.area, capture_output=True, text=True, timeout=15)
        self.assertEqual((pair.returncode, pair.stderr), (0, ""))
        comparison = json.loads(pair.stdout)
        self.assertEqual([comparison[role]["commits"]["candidato"] for role in ("anterior", "posterior")],
                         [self.first, self.second])
        hit, = comparison["solo_posterior"]
        self.assertEqual((hit["archivo"], hit["linea"], hit["impacto"]), (SOURCE, 1, IMPACT))
        self.assertEqual(before, snapshot_tree(self.root))

    def test_empty_no_match_and_invalid_arguments(self):
        empty = self.cli("--inventory")
        self.assertEqual((empty.returncode, empty.stderr, json.loads(empty.stdout)["registros"]), (0, "", []))
        self.collection()
        none = self.cli("--inventory", "--selected-path", "otro.py", "--status", "informe_disponible")
        self.assertEqual((none.returncode, none.stderr, json.loads(none.stdout)["registros"]), (0, "", []))
        for args in ((), ("--inventory", "--candidate", self.first),
                     ("--candidate", self.first, "--status", "interrumpida"),
                     ("--inventory", "--selected-path", "../fuera"), ("--inventory", "--status", "otro")):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertTrue(result.stderr)

    def test_read_error_and_unknown_selection_are_counted_separately(self):
        self.collection()
        broken = self.root / "copia"
        (broken / "materiales.json").write_text("truncado")
        answer = self.cli("--inventory", "--selected-path", SOURCE)
        result = json.loads(answer.stdout)
        self.assertEqual((answer.returncode, result["sin_clasificar"]), (1, 1))
        self.assertEqual([r["directorio"] for r in result["registros"]],
                         [str(self.root / "cálculo"), str(self.root / "inicial")])
        self.assertEqual([i["directorio"] for i in result["incidencias"]], [str(broken)])
        self.assertIn(str(broken), answer.stderr)

    def test_failed_attempt_without_any_commit_evidence(self):
        stopped = self.root / "fallo"
        write_review(stopped, None, [], incomplete=True)
        answer = self.cli("--inventory", "--status", "fallo_tecnico")
        self.assertEqual((answer.returncode, answer.stderr), (0, ""))
        row, = json.loads(answer.stdout)["registros"]
        self.assertEqual(row, {"directorio": str(stopped), "estado": "fallo_tecnico", "commit_candidato": None,
                               "commit_base": None, "origen_candidato": None, "archivos": None, "hallazgos": None})
        filtered = self.cli("--inventory", "--status", "fallo_tecnico", "--selected-path", SOURCE)
        result = json.loads(filtered.stdout)
        self.assertEqual((filtered.returncode, result["registros"], result["sin_clasificar"]), (1, [], 1))

    def test_directory_enumeration_error_has_no_invented_record_count(self):
        self.collection()
        inaccessible = self.root / "sin acceso"
        inaccessible.mkdir()
        scandir = os.scandir

        def selective_scandir(path):
            if Path(path) == inaccessible:
                raise PermissionError(errno.EACCES, "Permiso denegado", str(inaccessible))
            return scandir(path)

        stdout, stderr = StringIO(), StringIO()
        with patch("os.scandir", side_effect=selective_scandir), redirect_stdout(stdout), redirect_stderr(stderr):
            code = find_review_runs.main(["--root", str(self.root), "--inventory", "--selected-path", SOURCE,
                                          "--status", "informe_disponible", "--format", "json"])
        result = json.loads(stdout.getvalue())
        self.assertEqual((code, result["estado"], result["sin_clasificar"]), (1, "incompleta", 0))
        self.assertEqual([r["directorio"] for r in result["registros"]],
                         [str(self.root / "cálculo"), str(self.root / "inicial")])
        self.assertEqual([i["directorio"] for i in result["incidencias"]], [str(inaccessible)])
        self.assertIn(str(inaccessible), stderr.getvalue())
