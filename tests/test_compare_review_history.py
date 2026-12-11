import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from case_evidence import snapshot_tree
from evals.compare_review_runs.fixtures import git_fixture, materials_for, rewritten_pair, write_review
from code_review_orchestrator.diff_review.review_diff import json_bytes


ROOT = Path(__file__).resolve().parents[1]
PATH = "cálculo diario.py"
BODY = "def total():\n    subtotal = 0\n    return subtotal\n"
COMMON = "El subtotal pierde el saldo anterior."
NOVELTY = "El subtotal no está expresado en céntimos."
OTHER = "Falta aplicar el tope de la cuenta."


def spec(*impacts):
    return {"files": {PATH: BODY}, "findings": [[PATH, 2, impact] for impact in impacts]}


class CompareReviewHistory(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory(prefix="cro-test-history-")
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)

    def build(self, *specs):
        self.repo = self.root / "repo.git"
        parents = [({}, None), *((item["files"], index) for index, item in enumerate(specs, 1))]
        commits = git_fixture(self.repo, parents)
        self.inputs = self.root / "informes"
        self.inputs.mkdir()
        self.reports = []
        for index, item in enumerate(specs, 2):
            report = self.inputs / f"r{index - 1}"
            materials = materials_for(item, commits[index], commits[1], {})
            write_review(report, materials, item["findings"], incomplete=item.get("incomplete", False))
            self.reports.append(report)

    def run_command(self, command, *, cwd=ROOT):
        before = snapshot_tree(self.root)
        completed = subprocess.run([sys.executable, "-B", *command], cwd=cwd,
                                   env={**os.environ, "PYTHONPATH": str(ROOT)},
                                   capture_output=True, check=False, timeout=20)
        self.assertEqual(snapshot_tree(self.root), before)
        return completed

    def cli(self, *options, fmt="json", cwd=ROOT, reports=None):
        if reports is None:
            reports = self.reports
        return self.run_command(["-m", "code_review_orchestrator", "history", "--repo", self.repo,
                                 "--format", fmt, *options, *reports], cwd=cwd)

    def result(self, *options):
        call = self.cli(*options)
        self.assertEqual((call.returncode, call.stderr), (0, b""))
        result = json.loads(call.stdout)
        self.assertEqual(result["version"], 1)
        refs = [row["id"] for revision in result["revisiones"] for row in revision["observaciones"]]
        in_paths = [ref for trajectory in result["trayectorias"] for ref in trajectory["observaciones"]]
        self.assertEqual(sorted(in_paths), sorted(refs))
        self.assertEqual(len(set(refs)), result["recuentos"]["observaciones"])
        return result

    def rejected(self, *options, contains, **kwargs):
        call = self.cli(*options, **kwargs)
        self.assertEqual((call.returncode, call.stdout), (2, b""))
        self.assertIn(contains, call.stderr.decode())
        self.assertNotIn(b"Traceback", call.stderr)

    def generate_decisions(self, first, path):
        # La generación escribe el único artefacto nuevo; verificar los informes por separado.
        original = snapshot_tree(self.inputs)
        completed = subprocess.run(
            [sys.executable, "-B", "-m", "code_review_orchestrator", "compare", "--repo", self.repo,
             "--anterior", self.reports[first - 1], "--posterior", self.reports[first],
             "--generar-decisiones", path, "--format", "json"], capture_output=True, check=False, timeout=20)
        self.assertEqual((completed.returncode, completed.stderr), (0, b""))
        self.assertEqual(snapshot_tree(self.inputs), original)
        return json.loads(path.read_bytes())

    def path_hits(self, result, track):
        by_ref = {hit["id"]: hit for revision in result["revisiones"] for hit in revision["observaciones"]}
        return [by_ref[ref] for ref in track["observaciones"]]

    def test_move_then_git_rename_forms_one_three_observation_trajectory(self):
        name = "résumé final.py"
        shifted = "# Cálculo\n" + BODY
        self.build(spec(COMMON), {"files": {PATH: shifted}, "findings": [[PATH, 3, COMMON]]},
                   {"files": {name: shifted}, "findings": [[name, 3, COMMON]]})
        result = self.result()
        trajectory, = result["trayectorias"]
        hits = self.path_hits(result, trajectory)
        self.assertEqual([(x["revision"], x["archivo"], x["linea"], x["impacto"]) for x in hits],
                         [(1, PATH, 2, COMMON), (2, PATH, 3, COMMON), (3, name, 3, COMMON)])
        self.assertEqual([edge["procedencia"] for edge in trajectory["enlaces"]], ["automatica"] * 2)
        first, second = trajectory["enlaces"]
        self.assertIn("linea_literal_con_contexto_unico", first["motivos"])
        self.assertIn("renombre_git_blob_identico", second["motivos"])
        self.assertEqual(first["hasta"], second["desde"])
        terminal = self.cli(fmt="text").stdout.decode()
        self.assertIn("R1 → R2 → R3", terminal)
        self.assertIn(f"'{name}':3", terminal)

    def test_same_line_observations_keep_their_own_identity_when_indices_change(self):
        self.build(spec(COMMON, OTHER), spec(OTHER, COMMON), spec(COMMON))
        result = self.result()
        related = [[(hit["revision"], hit["indice"], hit["impacto"]) for hit in self.path_hits(result, track)]
                   for track in result["trayectorias"]]
        self.assertEqual(related, [[(1, 1, COMMON), (2, 2, COMMON), (3, 1, COMMON)],
                                   [(1, 2, OTHER), (2, 1, OTHER)]])
        self.assertEqual(result["trayectorias"][1]["salida"]["clasificacion"], "no_observados_en_posterior")
        self.assertEqual(result["recuentos"], {"revisiones": 3, "transiciones": 2, "observaciones": 5,
                                                "trayectorias": 2})

    def test_human_resolution_stays_bound_to_step_and_can_stop_at_middle_report(self):
        fixture = rewritten_pair()
        end = copy.deepcopy(fixture["later"])
        end["findings"][0][2] = "La media se interrumpe con una cantidad sin validar."
        self.build(fixture["older"], fixture["later"], end)
        path = self.root / "paso 1.json"
        template = self.generate_decisions(1, path)
        row, = template["decisiones"]
        reason = "La cantidad es el divisor renombrado y sigue sin validación."
        row.update(decision="misma", justificacion=reason)
        path.write_bytes(json_bytes(template))
        result = self.result("--decisiones", "1", path)
        first, last = result["trayectorias"]
        edge, = first["enlaces"]
        self.assertEqual((edge["procedencia"], edge["justificacion"], edge["transicion"]), ("humana", reason, 1))
        self.assertEqual(first["salida"]["transicion"], 2)
        self.assertEqual(first["salida"]["motivos"], ["mensaje_distinto_en_misma_linea"])
        self.assertEqual(first["salida"]["alternativas"], last["observaciones"])
        self.assertEqual([hit["revision"] for hit in self.path_hits(result, first)], [1, 2])
        applied, undecided = (step["resultado"] for step in result["transiciones"])
        self.assertIn("linea_y_mensaje_reescritos_en_mismo_tramo", applied["automatico"]["indeterminados"][0]["motivos"])
        self.assertEqual(len(undecided["indeterminados"]), 2)
        self.assertNotIn("decisiones_manuales", undecided)
        self.rejected("--decisiones", "1", path, "--decisiones", "2", path, contains="Transición R2 → R3")
        self.rejected("--decisiones", "1", path, "--decisiones", "1", path, contains="un solo archivo")
        self.rejected("--decisiones", "3", path, contains="fuera de rango")

        template["decisiones"].append({**row, "decision": "distintas"})
        path.write_bytes(json_bytes(template))
        failure = self.cli("--decisiones", "1", path)
        self.assertEqual((failure.returncode, failure.stdout), (2, b""))
        self.assertIn("Transición R1 → R2", failure.stderr.decode())
        self.assertIn(b"contradictorias", failure.stderr)

    def test_coverage_gap_and_criteria_changes_leave_endpoints_unlinked(self):
        outside = "configuración.py"
        files = {PATH: BODY, outside: "VERSION = 1\n"}
        first = {"files": files, "selected": [PATH], "findings": [[PATH, 2, COMMON]]}
        middle = {"files": files, "selected": [outside], "findings": [], "criteria": ["Revisar la versión."]}
        self.build(first, middle, first)
        result = self.result()
        old, new = result["trayectorias"]
        self.assertEqual([[hit["revision"] for hit in self.path_hits(result, track)] for track in (old, new)],
                         [[1], [3]])
        for border in (old["salida"], new["entrada"]):
            self.assertEqual(border["motivos"], ["archivo_fuera_de_alcance", "criterios_distintos"])
            self.assertEqual(border["alternativas"], [])
        self.assertFalse(old["enlaces"] or new["enlaces"])
        terminal = self.cli(fmt="text").stdout.decode()
        self.assertIn(f"Sin cobertura equivalente en R2: '{PATH}'", terminal)
        self.assertIn("criterios_añadidos", terminal)
        self.assertIn("La ausencia de un enlace deja abierta la continuidad", terminal)
        self.assertNotRegex(terminal, r"corregid|reintroducid|R1 → R3")

    def test_same_line_novelty_and_existing_trajectory_are_both_visible(self):
        self.build(spec(COMMON), spec(COMMON), spec(NOVELTY, COMMON))
        result = self.result()
        existing, new = result["trayectorias"]
        self.assertEqual([hit["impacto"] for hit in self.path_hits(result, existing)], [COMMON] * 3)
        later_hit, = self.path_hits(result, new)
        self.assertEqual((later_hit["revision"], later_hit["linea"], later_hit["impacto"]), (3, 2, NOVELTY))
        self.assertEqual(new["entrada"]["clasificacion"], "solo_posterior")
        self.assertEqual([hit["impacto"] for hit in result["transiciones"][1]["resultado"]["solo_posterior"]], [NOVELTY])

    def test_same_line_novelty_is_also_visible_while_another_link_is_uncertain(self):
        body = "def calcular(unidades):\n    if unidades < 0: return 0\n    return unidades\n"
        original = {"files": {PATH: body}, "findings": [[PATH, 2, COMMON]]}
        changed = {"files": {PATH: body.replace("< 0", "== 0")},
                   "findings": [[PATH, 2, COMMON], [PATH, 2, NOVELTY]]}
        self.build(original, original, changed)
        result = self.result()
        existing, open_end, new = result["trayectorias"]
        self.assertEqual([hit["revision"] for hit in self.path_hits(result, existing)], [1, 2])
        self.assertEqual(existing["salida"]["alternativas"], open_end["observaciones"])
        self.assertEqual(open_end["entrada"]["motivos"], ["ubicacion_no_confirmada"])
        novel, = self.path_hits(result, new)
        doubtful, = self.path_hits(result, open_end)
        self.assertEqual((novel["linea"], novel["impacto"], novel["evidencia"]),
                         (2, NOVELTY, doubtful["evidencia"]))
        self.assertEqual(new["entrada"]["clasificacion"], "solo_posterior")

    def test_manual_links_cannot_stitch_through_identical_copies_by_number(self):
        self.build(spec(COMMON), spec(COMMON, COMMON), spec(COMMON))
        arguments = []
        for step in (1, 2):
            path = self.root / f"decisiones-{step}.json"
            template = self.generate_decisions(step, path)
            self.assertEqual(len(template["decisiones"]), 2)
            # Ambos archivos eligen la primera copia de B. El ordinal
            # compartido podría parecer prueba de una trayectoria completa.
            template["decisiones"][0].update(decision="misma", justificacion="Se ha elegido la primera copia.")
            path.write_bytes(json_bytes(template))
            arguments.extend(("--decisiones", str(step), path))
        result = self.result(*arguments)
        middle = result["revisiones"][1]["observaciones"]
        self.assertEqual(len({hit["id"] for hit in middle}), 2)
        self.assertTrue(all(hit["indistinguible"] for hit in middle))
        self.assertEqual([len(track["observaciones"]) for track in result["trayectorias"]], [1, 1, 1, 1])
        first, *copies, last = result["trayectorias"]
        self.assertEqual(first["salida"]["alternativas"], [hit["id"] for hit in middle])
        self.assertEqual(last["entrada"]["alternativas"], [hit["id"] for hit in middle])
        for copy_track in copies:
            self.assertEqual(copy_track["entrada"]["clasificacion"], "indeterminado")
            self.assertEqual(copy_track["salida"]["clasificacion"], "indeterminado")
        for step in result["transiciones"]:
            self.assertEqual(len(step["resultado"]["en_ambas"]), 1)
            suspended, = step["decisiones_suspendidas"]
            self.assertEqual((suspended["procedencia"], suspended["motivo"]),
                             ("humana", "observaciones_indistinguibles"))
        output = self.cli(*arguments, fmt="text").stdout.decode()
        self.assertIn("observaciones_indistinguibles", output)
        self.assertNotIn("Trayectoria 1 · R1 → R2 → R3", output)

    def test_valid_empty_and_valid_incomplete_are_distinct_from_malformed(self):
        self.build(spec(COMMON), spec(), {**spec(), "incomplete": True}, spec(COMMON))
        result = self.result()
        self.assertEqual([rev["hallazgos"] for rev in result["revisiones"]], [1, 0, None, 1])
        self.assertEqual([step["resultado"]["estado"] for step in result["transiciones"]],
                         ["completa", "incompleta", "incompleta"])
        self.assertEqual(result["trayectorias"][0]["salida"]["clasificacion"], "no_observados_en_posterior")
        self.assertEqual(result["trayectorias"][1]["entrada"]["motivos"], ["falta_informe_completo"])
        output = self.cli(fmt="text").stdout.decode()
        self.assertIn("R2 · informe_disponible · hallazgos: 0", output)
        self.assertIn("R3 · fallo_tecnico · hallazgos: desconocido", output)
        record = self.reports[2] / "resultado.json"
        for malformed in (b"{", b'{"estado":"fallo_tecnico"}',
                          b'{"estado":"fallo_tecnico","version_registro":99,"respuesta":null,"revisor":null}'):
            with self.subTest(malformed=malformed):
                record.write_bytes(malformed)
                self.rejected(contains="R3")

    def test_determinism_and_relative_paths_from_another_directory(self):
        self.build(spec(COMMON), spec(COMMON, OTHER), spec(COMMON))
        first = self.cli()
        self.assertEqual(first.returncode, 0, first.stderr)
        renamed = self.root / "copia"
        shutil.copytree(self.inputs, renamed)
        reopened = self.cli(cwd=renamed, reports=[report.name for report in self.reports])
        self.assertEqual((reopened.returncode, reopened.stdout, reopened.stderr),
                         (first.returncode, first.stdout, first.stderr))
        self.assertEqual(snapshot_tree(renamed), snapshot_tree(self.inputs))
        self.rejected(reports=self.reports[:2], contains="al menos tres")


if __name__ == "__main__":
    unittest.main()
