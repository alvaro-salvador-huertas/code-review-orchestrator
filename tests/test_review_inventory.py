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
from code_review_orchestrator.saved_reviews import inventory
from code_review_orchestrator.diff_review.review_diff import json_bytes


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
        return subprocess.run([sys.executable, "-B", "-m", "code_review_orchestrator", "inventory", "--root", self.root,
                               "--format", fmt, *args], cwd=PROJECT, text=True, capture_output=True, timeout=15)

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
        pair = subprocess.run([sys.executable, "-B", "-m", "code_review_orchestrator", "compare", "--repo", repo,
                               "--anterior", older["directorio"], "--posterior", later["directorio"],
                               "--format", "json"], cwd=PROJECT, capture_output=True, text=True, timeout=15)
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

    def test_partial_archives_keep_verified_rows_in_inventory_and_candidate_search(self):
        self.collection()
        complete = self.root / "inicial"
        partial = self.root / "parcial"
        partial.mkdir()
        for name in ("materiales.json", "respuesta.schema.json", "instrucciones.txt"):
            shutil.copyfile(complete / name, partial / name)
        with_reviewer = self.root / "parcial con revisor"
        shutil.copytree(partial, with_reviewer)
        (with_reviewer / "revisor").mkdir()

        oversized = self.root / "extenso"
        shutil.copytree(self.root / "detenida", oversized)
        for name in ("respuesta.schema.json", "instrucciones.txt"):
            shutil.copyfile(complete / name, oversized / name)
        result = oversized / "resultado.json"
        result.write_bytes(result.read_bytes().ljust(256 * 1024, b" "))

        unrelated = self.root / "plan"
        unrelated.mkdir()
        (unrelated / "respuesta.schema.json").write_text("{}")
        (unrelated / "resultado.json").write_bytes(b'{"plan": []}'.ljust(256 * 1024, b" "))
        loose = self.root / "catálogo"
        loose.mkdir()
        (loose / "materiales.json").write_text("{}")

        issues = [(oversized, "supera el límite"), (partial, "Falta resultado.json"),
                  (with_reviewer, "Falta resultado.json")]
        before = snapshot_tree(self.root)
        available = ("copia", "cálculo", "inicial", "pruebas")
        inventory = ("--inventory",)
        route = ("--selected-path", SOURCE)
        status = ("--status", "informe_disponible")
        for args, locations, unknown in (
                (inventory, ("copia", "cálculo", "detenida", "inicial", "pruebas"), 0),
                (inventory + route, ("cálculo", "inicial"), 1),
                (inventory + status, available, 0),
                (inventory + route + status, ("cálculo", "inicial"), 0),
                (("--candidate", self.first), ("inicial",), None)):
            with self.subTest(args=args):
                answer = self.cli(*args)
                data = json.loads(answer.stdout)
                self.assertEqual((answer.returncode, data["estado"]), (1, "incompleta"))
                self.assertEqual(data.get("sin_clasificar"), unknown)
                self.assertEqual([r["directorio"] for r in data["registros"]],
                                 [str(self.root / name) for name in locations])
                initial, = [r for r in data["registros"] if r["directorio"] == str(complete)]
                self.assertEqual((initial["archivos"], initial["hallazgos"]), ([SOURCE], 0))
                self.assertEqual([i["directorio"] for i in data["incidencias"]], [str(d) for d, _ in issues])
                for issue, (directory, reason) in zip(data["incidencias"], issues, strict=True):
                    self.assertIn(reason, issue["detalle"])
                    self.assertIn(str(directory), answer.stderr)
                    self.assertIn(issue["detalle"], answer.stderr)
        self.assertEqual(snapshot_tree(self.root), before)

    def test_damaged_review_keeps_its_location_and_other_matches(self):
        self.collection()
        complete = self.root / "cálculo"
        partial = self.root / "copia parcial"
        shutil.copytree(complete, partial, ignore=shutil.ignore_patterns("resultado.json", "materiales.json"))
        (partial / "reserva.json").write_bytes(json_bytes({"max_invocaciones": 1}))
        header = self.root / "cabecera dañada"
        shutil.copytree(self.root / "detenida", header)
        for name in ("instrucciones.txt", "respuesta.schema.json"):
            shutil.copyfile(complete / name, header / name)
        path = header / "resultado.json"
        record = json.loads(path.read_bytes())
        del record["respuesta"]
        path.write_bytes(json_bytes(record))

        for args, locations in (
                (("--inventory", "--selected-path", SOURCE, "--status", "informe_disponible"),
                 ("cálculo", "inicial")),
                (("--candidate", self.second), ("copia", "cálculo", "detenida", "pruebas"))):
            with self.subTest(args=args):
                answer = self.cli(*args)
                data = json.loads(answer.stdout)
                self.assertEqual((answer.returncode, data["estado"]), (1, "incompleta"))
                self.assertEqual(data.get("sin_clasificar", 0), 0)
                self.assertEqual([r["directorio"] for r in data["registros"]],
                                 [str(self.root / name) for name in locations])
                self.assertEqual([i["directorio"] for i in data["incidencias"]], [str(header), str(partial)])
                for issue, reason in zip(data["incidencias"], ("respuesta", "resultado.json"), strict=True):
                    self.assertIn(reason, issue["detalle"])
                    self.assertIn(issue["directorio"], answer.stderr)
                    self.assertIn(issue["detalle"], answer.stderr)

    def test_materials_distinguish_partial_snapshot_and_contradictory_diff(self):
        self.collection()
        snapshot = self.root / "instantánea"
        data = materials_for({"snapshot": True, "files": {"total.cpp": "int valor;\n"}},
                             self.second, self.first, {})
        write_review(snapshot, data, [])
        (snapshot / "resultado.json").unlink()
        shutil.rmtree(snapshot / "revisor")
        damaged = self.root / "detenida"
        shutil.copyfile(self.root / "inicial/materiales.json", damaged / "materiales.json")
        answer = self.cli("--inventory", "--status", "interrumpida")
        result = json.loads(answer.stdout)
        self.assertEqual((answer.returncode, result["registros"], result["sin_clasificar"]), (1, [], 0))
        issue, = result["incidencias"]
        self.assertEqual(issue["directorio"], str(damaged))
        self.assertIn("diff_local", issue["detalle"])
        self.assertIn(str(damaged), answer.stderr)

    def test_snapshot_materials_do_not_hide_a_contradictory_report(self):
        complete = self.root / "revisión"
        files = {"total.cpp": "int valor;\n"}
        candidate, base = "2" * 40, "1" * 40
        data = materials_for({"files": files}, candidate, base, {})
        write_review(complete, data, [("total.cpp", 1, "Contrastar el valor inicial.")])
        snapshot = materials_for({"snapshot": True, "files": files}, candidate, base, {})
        (complete / "materiales.json").write_bytes(json_bytes(snapshot))
        answer = self.cli("--inventory")
        result = json.loads(answer.stdout)
        self.assertEqual((answer.returncode, result["registros"], result["sin_clasificar"]), (1, [], 0))
        issue, = result["incidencias"]
        self.assertEqual(issue["directorio"], str(complete))
        self.assertIn("lado fuera del alcance", issue["detalle"])
        self.assertIn(issue["detalle"], answer.stderr)

    def test_recognizable_result_limit_counts_utf8_bytes(self):
        write_review(self.root / "intento", None, [], incomplete=True)
        directory = self.root / "intento"
        (directory / "respuesta.schema.json").write_text("{}")
        (directory / "instrucciones.txt").write_text("Revisar el total.")
        path = directory / "resultado.json"
        record = json.loads(path.read_bytes())
        record.update(estado="interrumpida", detalle="Revisión interrumpida")
        raw = json.dumps(record, ensure_ascii=False).encode("utf-8")
        limit = 128 * 1024
        for size in (limit - 1, limit, limit + 1, 2 * limit):
            with self.subTest(size=size):
                content = raw.ljust(size, b" ")
                path.write_bytes(content)
                self.assertEqual(path.stat().st_size, size)
                self.assertLess(len(content.decode("utf-8")), size)
                self.assertEqual(json.loads(content), record)
                answer = self.cli("--inventory", "--status", "interrumpida")
                data = json.loads(answer.stdout)
                self.assertEqual(data["sin_clasificar"], 0)
                if size <= limit:
                    self.assertEqual((answer.returncode, answer.stderr, data["estado"], data["incidencias"]),
                                     (0, "", "completa", []))
                    row, = data["registros"]
                    self.assertEqual((row["directorio"], row["archivos"], row["hallazgos"]),
                                     (str(directory), None, None))
                else:
                    self.assertEqual((answer.returncode, data["estado"], data["registros"]), (1, "incompleta", []))
                    issue, = data["incidencias"]
                    self.assertEqual(issue["directorio"], str(directory))
                    self.assertIn("supera el límite", issue["detalle"])
                    self.assertIn(str(path), answer.stderr)

    def test_oversized_result_is_rejected_before_loading_materials(self):
        complete = self.root / "revisión"
        data = materials_for({"files": {SOURCE: "total = 0\n"}}, "2" * 40, "1" * 40, {})
        write_review(complete, data, [])
        path = complete / "resultado.json"
        path.write_bytes(path.read_bytes().ljust(131073, b" "))
        with patch("os.open", wraps=os.open) as opened:
            result = inventory.search(self.root)
        opened.assert_not_called()
        self.assertEqual(result["estado"], "incompleta")
        issue, = result["incidencias"]
        self.assertEqual(issue["directorio"], str(complete))
        self.assertIn("supera el límite", issue["detalle"])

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
        with patch.object(inventory.os, "scandir", side_effect=selective_scandir) as scan, \
                redirect_stdout(stdout), redirect_stderr(stderr):
            code = inventory.main(["--root", str(self.root), "--inventory", "--selected-path", SOURCE,
                                   "--status", "informe_disponible", "--format", "json"])
        scan.assert_any_call(str(inaccessible))
        result = json.loads(stdout.getvalue())
        self.assertEqual((code, result["estado"], result["sin_clasificar"]), (1, "incompleta", 0))
        self.assertEqual([r["directorio"] for r in result["registros"]],
                         [str(self.root / "cálculo"), str(self.root / "inicial")])
        self.assertEqual([i["directorio"] for i in result["incidencias"]], [str(inaccessible)])
        self.assertIn(str(inaccessible), stderr.getvalue())

    def test_partial_original_can_be_listed_without_stat_permission(self):
        complete = self.root / "completa"
        data = materials_for({"files": {SOURCE: "total = 0\n"}}, "2" * 40, "1" * 40, {})
        write_review(complete, data, [])
        partial = self.root / "archivo parcial"
        reviewer = partial / "revisor"
        shutil.copytree(complete / "revisor", reviewer)
        original = reviewer / "respuesta_original.json"
        lstat, scandir = Path.lstat, os.scandir

        def cannot_stat(path):
            if path == original:
                raise PermissionError(errno.EACCES, "Permiso denegado", str(path))
            return lstat(path)

        for can_list, expected_issue in ((True, partial), (False, reviewer)):
            with self.subTest(can_list=can_list):
                def list_directory(path):
                    if not can_list and Path(path) == reviewer:
                        raise PermissionError(errno.EACCES, "Permiso denegado", str(path))
                    return scandir(path)

                with patch.object(Path, "lstat", cannot_stat), patch("os.scandir", side_effect=list_directory):
                    result = inventory.search(self.root)
                self.assertEqual((result["estado"], result["sin_clasificar"]), ("incompleta", 0))
                self.assertEqual([row["directorio"] for row in result["registros"]], [str(complete)])
                issue, = result["incidencias"]
                self.assertEqual(issue["directorio"], str(expected_issue))
                self.assertIn("Falta resultado.json" if can_list else "Permiso denegado", issue["detalle"])
