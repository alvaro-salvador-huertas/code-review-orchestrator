import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from case_evidence import snapshot_tree
from evals.compare_review_runs.fixtures import materials_for, write_review
from code_review_orchestrator.diff_review.review_diff import json_bytes


PROJECT = Path(__file__).resolve().parents[1]
BASE, CANDIDATE, NEXT = "1" * 40, "2" * 40, "3" * 40
FILE = "cálculo diario.py"


class FindReviewRuns(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.area = Path(area.name)
        self.collection = self.area / "colección local"
        self.collection.mkdir()

    def archive(self, path, *, base=BASE, candidate=CANDIDATE, selected=FILE, incomplete=False):
        materials = materials_for({"files": {selected: "valor = 1\n"}}, candidate, base, {})
        write_review(path, materials, [], incomplete=incomplete)
        if incomplete:
            (path / "materiales.json").write_bytes(json_bytes(materials))
        return path

    def cli(self, candidate=CANDIDATE, root=None, fmt="json"):
        return subprocess.run([sys.executable, "-B", "-m", "code_review_orchestrator", "inventory",
                               "--root", self.collection if root is None else root,
                               "--candidate", candidate, "--format", fmt], cwd=PROJECT,
                              capture_output=True, text=True, timeout=15)

    def test_exact_field_nested_locations_and_direct_root(self):
        late = self.archive(self.collection / "z última", selected="otra.py")
        early = self.archive(self.collection / "a" / "revisión anidada")
        copy = self.collection / "copia"
        # Legado sin version_registro, aceptado por el comparador.
        result = json.loads((early / "resultado.json").read_bytes())
        del result["version_registro"]
        (early / "resultado.json").write_bytes(json_bytes(result))
        shutil.copytree(early, copy)
        self.archive(self.collection / CANDIDATE, base=CANDIDATE, candidate=NEXT)
        (self.collection / "vista-previa.json").write_bytes(json_bytes({"commit_candidato": CANDIDATE}))
        irrelevant = self.collection / "evaluador"
        irrelevant.mkdir()
        (irrelevant / "resultado.json").write_bytes(json_bytes({"estado": "aprobada", "commit_candidato": CANDIDATE}))
        snapshot = materials_for({"files": {FILE: "valor = 1\n"}, "snapshot": True}, CANDIDATE, BASE, {})
        write_review(self.collection / "instantánea", snapshot, [])
        before = snapshot_tree(self.collection)
        answer = self.cli()
        self.assertEqual((answer.returncode, answer.stderr), (0, ""))
        rows = json.loads(answer.stdout)["registros"]
        self.assertEqual([(r["directorio"], r["archivos"], r["hallazgos"]) for r in rows],
                         [(str(early), [FILE], 0), (str(copy), [FILE], 0), (str(late), ["otra.py"], 0)])
        self.assertEqual(json.loads(self.cli(root=early).stdout)["registros"], rows[:1])
        self.assertIn(str(early), self.cli(fmt="text").stdout)
        self.assertEqual(before, snapshot_tree(self.collection))
        original = self.collection.rename(self.area / "original")
        self.collection.mkdir()
        for item in reversed(list(original.iterdir())):
            item.rename(self.collection / item.name)
        self.assertEqual(self.cli().stdout, answer.stdout)

    def test_invalid_args_and_empty_collection(self):
        for root, sha in ((self.collection / "ausente", CANDIDATE), (self.collection, "abc")):
            response = self.cli(sha, root)
            self.assertEqual(response.returncode, 2)
            self.assertTrue(response.stderr)
            self.assertEqual(response.stdout, "")
        response = self.cli("a" * 64)
        self.assertEqual((response.returncode, response.stderr), (0, ""))
        empty = json.loads(response.stdout)
        self.assertEqual((empty["estado"], empty["registros"], empty["incidencias"]), ("completa", [], []))

    def test_damage_keeps_valid_rows_and_directory_symlinks_stay_outside(self):
        good = self.archive(self.collection / "completo")
        bad = self.archive(self.collection / "dañado")
        (bad / "materiales.json").write_text("truncado")
        external = self.archive(self.area / "externo")
        (self.collection / "fuera").symlink_to(external, target_is_directory=True)
        (self.collection / "ciclo").symlink_to(self.collection, target_is_directory=True)
        answer = self.cli()
        self.assertEqual(answer.returncode, 1)
        self.assertIn(str(bad), answer.stderr)
        partial = json.loads(answer.stdout)
        self.assertEqual(partial["estado"], "incompleta")
        self.assertEqual([r["directorio"] for r in partial["registros"]], [str(good)])
        self.assertEqual([i["directorio"] for i in partial["incidencias"]], [str(bad)])

    def test_incomplete_report_is_not_zero_or_a_failed_search(self):
        stopped = self.archive(self.collection / "detenida", incomplete=True)
        answer = self.cli()
        self.assertEqual((answer.returncode, answer.stderr), (0, ""))
        row, = json.loads(answer.stdout)["registros"]
        self.assertEqual((row["estado"], row["hallazgos"], row["archivos"]), ("fallo_tecnico", None, [FILE]))
        (stopped / "materiales.json").unlink()
        answer = self.cli()
        self.assertEqual(answer.returncode, 1)
        self.assertIn("identificar el candidato", answer.stderr)
        self.assertEqual(json.loads(answer.stdout)["registros"], [])
        path = stopped / "resultado.json"
        record = json.loads(path.read_bytes())
        record.update(estado="interrumpida", diff_local={"base": NEXT, "ancestro_comun": BASE,
                                                       "candidato": CANDIDATE})
        path.write_bytes(json_bytes(record))
        answer = self.cli()
        self.assertEqual((answer.returncode, answer.stderr), (0, ""))
        row, = json.loads(answer.stdout)["registros"]
        self.assertEqual((row["directorio"], row["commit_base"], row["estado"], row["hallazgos"], row["archivos"]),
                         (str(stopped), BASE, "interrumpida", None, None))
        record["diff_local"]["candidato"] = "referencia-sin-resolver"
        path.write_bytes(json_bytes(record))
        rejected = self.cli()
        self.assertEqual(rejected.returncode, 1)
        self.assertIn("Metadatos de diff_local inválidos", rejected.stderr)

    def test_demo_discovers_the_pair_and_passes_it_to_the_comparator(self):
        demo = self.area / "demo"
        command = [sys.executable, "-B", str(PROJECT / "examples/compare_review_runs/demo.py"),
                   "--buscar", "--output", str(demo)]
        shown = subprocess.run(command, cwd=self.area, text=True, capture_output=True, timeout=20)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        commits = [line.split()[1] for line in shown.stdout.splitlines() if line.startswith("Candidato ")]
        self.assertEqual(len(commits), 2)
        archive = demo / "revisiones guardadas"
        old, = json.loads(self.cli(commits[0], archive).stdout)["registros"]
        two = json.loads(self.cli(commits[1], archive).stdout)["registros"]
        self.assertEqual([row["archivos"] for row in two], [["helper.py"], ["report final.py"]])
        new, = [row for row in two if row["archivos"] == old["archivos"]]
        comparison = subprocess.run([sys.executable, "-B", "-m", "code_review_orchestrator", "compare",
                                     "--repo", demo / "repo.git", "--anterior", old["directorio"],
                                     "--posterior", new["directorio"], "--format", "json"],
                                    check=True, text=True, capture_output=True, timeout=15)
        pair = json.loads(comparison.stdout)
        self.assertEqual([pair[side]["commits"]["candidato"] for side in ("anterior", "posterior")], commits)
        hit, = pair["solo_posterior"]
        self.assertEqual((hit["archivo"], hit["linea"]), ("report final.py", 3))
        self.assertIn(f'- `report final.py`:3 (candidato) · `{hit["impacto"]}`', shown.stdout)
