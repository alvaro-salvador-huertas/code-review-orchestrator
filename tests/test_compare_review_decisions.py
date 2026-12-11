import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from case_evidence import snapshot_tree
from evals.compare_review_runs.evaluate import CASES, expected_sets, extract
from evals.compare_review_runs.fixtures import build_cases, rewritten_pair
from code_review_orchestrator.diff_review.review_diff import json_bytes


ROOT = Path(__file__).resolve().parents[1]
WHY = "Ambas citas muestran una división entera con el mismo divisor sin validar."
REWRITE = "linea_y_mensaje_reescritos_en_mismo_tramo"
NOVELTY = ["media.py", 5, "El límite puede causar una respuesta incompleta."]


class CompareReviewDecisions(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory(prefix="cro-test-decisions-")
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)

    def make(self, case):
        self.repo = build_cases(self.root / "fixture", [case])
        self.trial = self.repo.parent / case["id"]
        self.path = self.root / "decisiones.json"
        self.before = snapshot_tree(self.trial)
        self.addCleanup(self.assert_inputs_unchanged)

    def assert_inputs_unchanged(self):
        self.assertEqual(self.before, snapshot_tree(self.trial))

    def cli(self, *extra, left=None, right=None, cwd=None, json_output=True):
        command = [sys.executable, "-B", "-m", "code_review_orchestrator", "compare", "--repo", self.repo,
                   "--anterior", left or self.trial / "older", "--posterior", right or self.trial / "later", "--ci"]
        if json_output:
            command.extend(("--format", "json"))
        return subprocess.run([*command, *extra], cwd=cwd,
                              env={**os.environ, "PYTHONPATH": str(ROOT)},
                              text=True, capture_output=True, check=False, timeout=15)

    def generate(self, code=2):
        response = self.cli("--generar-decisiones", self.path)
        return self.result(response, code), json.loads(self.path.read_bytes())

    def result(self, process, code):
        self.assertEqual(process.returncode, code, process.stderr)
        self.assertEqual(process.stderr, "")
        return json.loads(process.stdout)

    def decide(self, document, index=0, verdict="misma", reason=WHY):
        document["decisiones"][index].update(decision=verdict, justificacion=reason)
        self.path.write_bytes(json_bytes(document))

    def apply(self, code):
        return self.result(self.cli("--aplicar-decisiones", self.path), code)

    def assert_invalid(self, process, message):
        self.assertEqual(process.returncode, 2)
        self.assertEqual(process.stdout, "")
        self.assertIn(self.path.name, process.stderr)
        self.assertIn(message, process.stderr)
        self.assertNotIn("Traceback", process.stderr)

    def test_confirm_rewrite_keeps_automatic_evidence_and_replays(self):
        self.make(rewritten_pair())
        baseline = self.result(self.cli(), 2)
        automatic, document = self.generate()
        self.assertEqual(automatic, baseline)
        self.assertEqual(document["version"], 1)
        self.assertEqual(document["decisiones"][0]["decision"], None)
        self.assertEqual([(row["hallazgo"]["evidencia"].strip(), row["motivos"])
                          for row in document["hallazgos_indeterminados"]],
                         [("return a // b", [REWRITE]), ("return total // cantidad", [REWRITE])])
        self.decide(document)
        edited = self.path.read_bytes()
        effective = self.apply(0)
        self.assertEqual(effective, self.apply(0))
        self.assertEqual(self.path.read_bytes(), edited)
        self.assertEqual(effective["automatico"], baseline)
        self.assertEqual(effective["indeterminados"], [])
        pair, = effective["en_ambas"]
        self.assertEqual((pair["procedencia"], pair["justificacion"]), ("humana", WHY))
        decision, = effective["decisiones_manuales"]
        self.assertEqual((decision["decision"], decision["motivo_automatico"], decision["justificacion"]),
                         ("misma", REWRITE, WHY))
        shown = self.cli("--aplicar-decisiones", self.path, json_output=False)
        self.assertEqual(shown.returncode, 0)
        for value in ("Resultado automático", "Resultado efectivo", "Decisiones humanas: 1", REWRITE, WHY):
            self.assertIn(value, shown.stdout)

    def test_independent_novelty_stays_visible_when_ci_goes_from_two_to_one(self):
        case = rewritten_pair()
        case["later"]["findings"].insert(0, NOVELTY)
        self.make(case)
        automatic, document = self.generate()
        self.assertEqual([hit["impacto"] for hit in automatic["solo_posterior"]], [NOVELTY[2]])
        self.decide(document)
        effective = self.apply(1)
        self.assertEqual(effective["automatico"], automatic)
        self.assertEqual(effective["solo_posterior"], automatic["solo_posterior"])
        self.assertEqual(effective["en_ambas"][0]["posterior"]["indice"], 2)

    def test_markdown_uses_the_effective_classification(self):
        case = rewritten_pair()
        case["later"]["findings"].insert(0, NOVELTY)
        self.make(case)
        automatic, document = self.generate()
        self.decide(document)
        effective = self.apply(1)
        shown = self.cli("--aplicar-decisiones", self.path, "--format", "markdown", json_output=False)
        self.assertEqual(shown.returncode, 1, shown.stderr)
        self.assertEqual(shown.stderr, "")
        self.assertIn(effective["solo_posterior"][0]["impacto"], shown.stdout)
        self.assertIn("La comparación no identifica hallazgos pendientes de clasificar.", shown.stdout)
        for row in automatic["indeterminados"]:
            self.assertNotIn(row["hallazgo"]["impacto"], shown.stdout)

    def test_confirmation_does_not_consume_the_novelty_on_the_same_line(self):
        case = rewritten_pair()
        novelty = "La división entera descarta la parte fraccionaria."
        case["later"]["findings"].insert(0, ["media.py", 3, novelty])
        self.make(case)
        automatic, document = self.generate()
        self.assertEqual(automatic["indeterminados"][0]["alternativas"], [1, 2])
        self.assertEqual(automatic["solo_posterior"], [])
        # La fila del archivo puede cambiar de posición; la decisión sigue
        # seleccionando el hallazgo posterior #2 por su identidad.
        document["decisiones"].reverse()
        self.decide(document)
        effective = self.apply(1)
        self.assertEqual(effective["indeterminados"], [])
        self.assertEqual([(hit["indice"], hit["impacto"]) for hit in effective["solo_posterior"]], [(1, novelty)])
        self.assertEqual(effective["en_ambas"][0]["posterior"]["indice"], 2)

    def test_distinct_eliminates_only_one_alternative(self):
        case = rewritten_pair()
        case["later"]["findings"].append(["media.py", 3, "La media descarta cualquier parte fraccionaria."])
        self.make(case)
        automatic, document = self.generate()
        self.assertEqual(automatic["indeterminados"][0]["alternativas"], [1, 2])
        self.decide(document, 1, "distintas", "Ese hallazgo describe el truncamiento del cociente.")
        effective = self.apply(2)
        self.assertEqual([row["alternativas"] for row in effective["indeterminados"]], [[1], [1]])
        self.assertEqual([row["hallazgo"]["indice"] for row in effective["indeterminados"]], [1, 1])
        self.assertEqual([hit["indice"] for hit in effective["solo_posterior"]], [2])
        shown = self.cli("--aplicar-decisiones", self.path, json_output=False)
        self.assertEqual(shown.returncode, 2)
        self.assertIn("alternativas: [1]", shown.stdout.split("Resultado efectivo")[1])
        self.assertIn("truncamiento", shown.stdout)
        self.decide(document, 0, "distintas", "Se ha verificado que se refieren a contratos diferentes.")
        effective = self.apply(1)
        self.assertEqual([hit["indice"] for hit in effective["no_observados_en_posterior"]], [1])
        self.assertEqual([hit["indice"] for hit in effective["solo_posterior"]], [1, 2])

    def test_partial_decision_preserves_disjoint_findings_and_conflict_is_atomic(self):
        case = rewritten_pair()
        second = "salida.py"
        for side in ("older", "later"):
            case[side]["files"][second] = "TOPE = 10\n"
        case["older"]["findings"].append([second, 1, "El límite puede causar una respuesta incompleta."])
        case["later"]["findings"].append([second, 1, "El tope actual reduce la cobertura de la respuesta."])
        self.make(case)
        automatic, document = self.generate()
        self.assertEqual(len(document["decisiones"]), 2)
        self.decide(document)
        effective = self.apply(2)
        self.assertEqual(effective["indeterminados"],
                         [row for row in automatic["indeterminados"] if row["hallazgo"]["archivo"] == second])
        self.assertEqual(len(effective["decisiones_manuales"]), 1)
        document["decisiones"].append(dict(document["decisiones"][0]))
        self.decide(document, 2, "distintas")
        self.assert_invalid(self.cli("--aplicar-decisiones", self.path), "contradictorias")
        self.assertEqual(self.result(self.cli(), 2), automatic)

    def test_all_rows_are_validated_even_after_a_valid_confirmation(self):
        case = rewritten_pair()
        case["later"]["findings"].append(["media.py", 3, "La media descarta cualquier parte fraccionaria."])
        self.make(case)
        _, document = self.generate()
        self.decide(document)
        second = document["decisiones"][1]
        original = dict(second)
        for updates, message in (
                ({"posterior": "0" * 64 + ":1"}, "referencia posterior inexistente"),
                ({"decision": "distintas", "justificacion": " \t\n"}, "decisiones[1].justificacion"),
                ({"decision": "corregida", "justificacion": WHY}, "misma, distintas o null"),
                ({"decision": "misma", "justificacion": WHY}, "hallazgo anterior ya está emparejado"),
                ({"motivo_automatico": "otro_motivo"}, "alternativa automática")):
            with self.subTest(message=message):
                second.update(original, **updates)
                self.path.write_bytes(json_bytes(document))
                self.assert_invalid(self.cli("--aplicar-decisiones", self.path), message)

    def test_fingerprints_reject_swaps_modifications_and_reordering_but_allow_reopening(self):
        case = rewritten_pair()
        case["later"]["findings"].append(NOVELTY)
        self.make(case)
        automatic, document = self.generate()
        self.decide(document)
        self.assert_invalid(self.cli("--aplicar-decisiones", self.path, left=self.trial / "later",
                                     right=self.trial / "older"), "par ordenado")
        reopened = self.root / "reopened"
        shutil.copytree(self.trial, reopened)
        command = ("--aplicar-decisiones", "../decisiones.json")
        self.assertEqual(self.result(self.cli(*command, left="older", right="later", cwd=reopened), 1)["automatico"],
                         automatic)
        outcome = reopened / "later/resultado.json"
        raw = reopened / "later/revisor/respuesta_original.json"
        original_raw, original_outcome = raw.read_bytes(), outcome.read_bytes()
        raw.write_bytes(original_raw + b"\n")
        self.assert_invalid(self.cli(*command, left="older", right="later", cwd=reopened), "huellas")
        raw.write_bytes(original_raw)
        result = json.loads(original_outcome)
        result["respuesta"]["hallazgos"].reverse()
        outcome.write_bytes(json_bytes(result))
        raw.write_bytes(json_bytes(result["respuesta"]))
        self.assert_invalid(self.cli(*command, left="older", right="later", cwd=reopened), "huellas")
        # La inversión seguía siendo una revisión válida antes de comprobar las huellas.
        self.assertEqual(self.result(self.cli(left="older", right="later", cwd=reopened), 2)["estado"], "completa")

    def test_distinct_preserves_changed_criteria_and_missing_git(self):
        case = rewritten_pair()
        case["older"]["findings"] = [["media.py", 5, "El límite reduce la cobertura."]]
        case["later"]["findings"] = case["older"]["findings"]
        case["later"]["criteria"] = ["Revisar el límite de salida."]
        case["missing_git"] = True
        self.make(case)
        automatic, document = self.generate()
        self.assertEqual(len(document["decisiones"]), 1)
        self.decide(document, verdict="distintas")
        effective = self.apply(2)
        self.assertEqual(effective["alcance"], automatic["alcance"])
        self.assertEqual(len(effective["indeterminados"]), 2)
        for row in effective["indeterminados"]:
            self.assertEqual(row["alternativas"], [])
            self.assertEqual(row["motivos"], ["criterios_distintos", "git_no_disponible"])
        self.assertFalse(effective["solo_posterior"])

    def test_incomplete_review_stays_incomplete_with_empty_decisions(self):
        case = rewritten_pair()
        case["later"]["incomplete"] = True
        self.make(case)
        automatic, document = self.generate()
        self.assertEqual(document["decisiones"], [])
        effective = self.apply(2)
        self.assertEqual(effective["indeterminados"], automatic["indeterminados"])
        self.assertEqual(effective["estado"], "incompleta")
        self.assertEqual(effective["indeterminados"][0]["motivos"], ["falta_informe_completo"])

    def test_busy_destination_is_preserved(self):
        self.make(rewritten_pair())
        original = b"Decisiones archivadas.\n"
        self.path.write_bytes(original)
        self.assert_invalid(self.cli("--generar-decisiones", self.path), "El destino ya existe")
        self.assertEqual(self.path.read_bytes(), original)

    def test_unmodified_cli_retains_all_corpus_classifications(self):
        cases = json.loads(CASES.read_bytes())
        self.assertEqual(len(cases), 36)
        self.repo = build_cases(self.root / "corpus", cases)
        for case in cases:
            with self.subTest(case=case["id"]):
                self.trial = self.repo.parent / case["id"]
                before = snapshot_tree(self.trial)
                process = self.cli()
                self.assertIn(process.returncode, (0, 1, 2))
                self.assertEqual(process.stderr, "")
                document = json.loads(process.stdout)
                self.assertNotIn("automatico", document)
                self.assertEqual(extract(document), expected_sets(case["expected"]))
                self.assertEqual(snapshot_tree(self.trial), before)
