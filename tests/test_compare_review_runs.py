import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import compare_review_runs as comparison
from case_evidence import snapshot_tree
from evals.compare_review_runs.evaluate import CASES, evaluate
from evals.compare_review_runs.fixtures import build_cases
from evals.compare_review_runs.stress import ADVANCED, advanced_case
from examples.compare_review_runs.demo import simulated_review
import review_diff


ROOT = Path(__file__).resolve().parents[1]
FILE = "report final.py"
BODY = "def report():\n    subtotal = 0\n    return subtotal\n"
HIT = [FILE, 2, "Check the total."]


def report(annotations, text=BODY, **extra):
    return {"files": {FILE: text}, "findings": annotations, **extra}


class CompareReviewRuns(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory(prefix="cro-test-compare-")
        self.addCleanup(area.cleanup)
        self.directory = Path(area.name)

    def make(self, ident, earlier, later):
        root = self.directory / ident
        repo = build_cases(root, [{"id": ident, "older": earlier, "later": later}])
        return repo, root / ident

    def cli(self, repo, trial, *extra):
        return subprocess.run([sys.executable, "-B", str(ROOT / "compare_review_runs.py"), "--repo", str(repo),
                               "--anterior", str(trial / "older"), "--posterior", str(trial / "later"), *extra],
                              text=True, capture_output=True, check=False, timeout=15)

    def test_independent_corpus(self):
        cases = json.loads(CASES.read_text())
        self.assertEqual(len([case for case in cases if case["split"] == "heldout"]), 12)
        result = evaluate(cases, self.directory / "fixture")
        self.assertEqual([row["id"] for row in result["cases"] if not row["matcher_exact"]], [])

    def test_additional_seeded_regressions(self):
        cases = [advanced_case(20000 + offset) for offset in range(len(ADVANCED))]
        evaluation = evaluate(cases, self.directory / "fixture")
        self.assertEqual([row["id"] for row in evaluation["cases"] if not row["matcher_exact"]], [])

    def test_native_unicode_diff_is_saved_and_compared(self):
        old_path, new_path = "cafe\u0301  final.py", "新しい  📄.py"
        repo, trial = self.make(
            "unicode",
            {"files": {old_path: BODY}, "findings": [[old_path, 2, "Check the total."]]},
            {"files": {new_path: "# New header\n" + BODY}, "findings": [[new_path, 3, "Check the total."]]},
        )
        for label, saved, name, line in (("older", "older-native", old_path, 2),
                                         ("later", "later-native", new_path, 3)):
            commits = comparison.read_review(trial / label).commits
            inventory = review_diff.list_local_files(repo, commits["base"], commits["candidato"],
                                                     reviewable_only=True)
            self.assertEqual([row["ruta"] for row in inventory["archivos"]], [name])
            simulated_review(repo, trial / saved, commits["base"], commits["candidato"], [name],
                             [(name, line, "Check the total.")])
        older, later = (comparison.read_review(trial / label) for label in ("older-native", "later-native"))
        match = comparison.compare(older, later, comparison.LocalGit(repo))["en_ambas"]
        self.assertEqual([(row["anterior"]["archivo"], row["posterior"]["archivo"]) for row in match],
                         [(old_path, new_path)])

    def test_ci_exit_codes_have_same_output_contract(self):
        exact = report([HIT])
        trials = [
            ("both", exact, exact, 0, "en_ambas", 1),
            ("new", report([]), exact, 1, "solo_posterior", 1),
            ("omitted", exact, report([]), 0, "no_observados_en_posterior", 1),
            ("unknown", exact, report([], incomplete=True), 2, "indeterminados", 1),
            ("changed-criteria", report([]), report([], criteria=["Different criterion."]), 2, "indeterminados", 0),
        ]
        for name, old, new, code, group, size in trials:
            with self.subTest(name=name):
                repo, trial = self.make(name, old, new)
                before = snapshot_tree(trial)
                text = self.cli(repo, trial, "--ci")
                data = self.cli(repo, trial, "--ci", "--format", "json")
                self.assertEqual((text.returncode, data.returncode), (code, code), data.stderr)
                self.assertIn(f"{group}: {size}", text.stdout.splitlines())
                self.assertEqual(json.loads(data.stdout)["recuentos"][group], size)
                self.assertEqual(before, snapshot_tree(trial))
                if code == 2 and name == "unknown":
                    self.assertIsNone(json.loads(data.stdout)["posterior"]["hallazgos"])
                if code == 1:
                    self.assertEqual(self.cli(repo, trial).returncode, 0)

    def test_confirmed_new_never_overrides_uncertainty(self):
        prior = report([HIT])
        later = report([[FILE, 2, "Unclear equivalent wording."], [FILE, 3, "Review the return value."]])
        repo, trial = self.make("priority", prior, later)
        result = self.cli(repo, trial, "--ci", "--format", "json")
        self.assertEqual(result.returncode, 2)
        counts = json.loads(result.stdout)["recuentos"]
        self.assertEqual((counts["solo_posterior"], counts["indeterminados"]), (1, 2))

    def test_archived_response_inconsistent_or_missing_is_incomplete(self):
        repo, trial = self.make("mismatch", report([HIT]), report([HIT]))
        archive = trial / "later/resultado.json"
        result = json.loads(archive.read_bytes())
        result["respuesta"]["hallazgos"][0]["linea"] = 3
        archive.write_bytes(review_diff.json_bytes(result))
        invalid = self.cli(repo, trial, "--format", "json")
        doc = json.loads(invalid.stdout)
        self.assertEqual(invalid.returncode, 2)
        self.assertIsNone(doc["posterior"]["hallazgos"])
        self.assertIn("inconsistente", doc["posterior"]["detalle"])
        self.assertEqual(len(doc["indeterminados"]), 1)
        raw = trial / "older/revisor/respuesta_original.json"
        alternate = raw.with_name("copy.json")
        raw.rename(alternate)
        raw.symlink_to(alternate)
        unreadable = comparison.read_review(trial / "older")
        self.assertIsNone(unreadable.findings)
        self.assertIn("Archivo no regular", unreadable.error)

    def test_control_guard_change_and_blank_lines(self):
        earlier = ("def inspect(flag):\n"
                   "    if flag:\n"
                   "        warning('same')\n"
                   "    return None\n"
                   "\nFORMAT = 1\n\ndef helpers():\n    return True\n")
        later = ("def inspect(flag):\n"
                 "    if flag == 'other':\n"
                 "        return 2\n"
                 "    elif flag:\n"
                 "        warning('same')\n"
                 "    return None\n"
                 "\n# New comment\nFORMAT = 1\n\ndef helpers():\n    return True\n")
        old = report([[FILE, 3, "Review the guard."], [FILE, 6, "Review the constant."]], earlier)
        new = report([[FILE, 5, "Review the guard."], [FILE, 9, "Review the constant."]], later)
        repo, trial = self.make("lexical", old, new)
        result = self.cli(repo, trial, "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = json.loads(result.stdout)
        self.assertEqual([(row["anterior"]["linea"], row["posterior"]["linea"]) for row in doc["en_ambas"]], [(6, 9)])
        self.assertEqual([row["hallazgo"]["linea"] for row in doc["indeterminados"]], [3, 5])

    def test_multiline_with_header_change_is_visible(self):
        earlier = ("def run():\n"
                   "    with open(\n"
                   "        record,\n"
                   "        'w',\n"
                   "    ) as stream:\n"
                   "        return stream\n")
        later = earlier.replace("with open(", "with configure(), open(")
        observation = [[FILE, 3, "Check which context opens the file."]]
        repo, trial = self.make("with-header", report(observation, earlier), report(observation, later))
        result = self.cli(repo, trial, "--format", "json")
        self.assertEqual(result.returncode, 0)
        counts = json.loads(result.stdout)["recuentos"]
        self.assertEqual((counts["en_ambas"], counts["indeterminados"]), (0, 2))

    def test_edited_rename_with_other_changes_in_the_tree(self):
        long_body = BODY + "# Preserve this report description for the customer.\n"
        older = {"files": {FILE: long_body, "removed.py": "deleted = None\n"},
                 "findings": [HIT]}
        new = "updated  report.py"
        later = {"files": {new: "# Header\n" + long_body, "unrelated.py": "import argparse\n"},
                 "findings": [[new, 3, HIT[2]]]}
        repo, trial = self.make("extra-deletes-additions", older, later)
        document = json.loads(self.cli(repo, trial, "--format", "json").stdout)
        self.assertEqual(document["recuentos"]["en_ambas"], 1)
        self.assertIn("renombre_git_con_edicion_unico", document["en_ambas"][0]["motivos"])

    def test_edited_rename_with_an_unreviewed_alternative_stays_open(self):
        long_body = BODY + "# Preserve this report description for the customer.\n"
        older = {"files": {FILE: long_body}, "findings": [HIT]}
        new = "updated  report.py"
        later = {"files": {new: "# Header\n" + long_body, "alternate.py": "# Alternate header\n" + long_body},
                 "selected": [new], "findings": [[new, 3, HIT[2]]]}
        repo, trial = self.make("hidden-competing-rename", older, later)
        document = json.loads(self.cli(repo, trial, "--format", "json").stdout)
        self.assertEqual(document["recuentos"]["en_ambas"], 0)
        self.assertEqual(document["recuentos"]["indeterminados"], 2)
        self.assertEqual([item["alternativas"] for item in document["indeterminados"]], [[1], [1]])

    def assert_ci_result(self, repo, trial, code, *, pairs=0, new=0, absent=0, unknown=0, reason=None):
        response = self.cli(repo, trial, "--ci", "--format", "json")
        document = json.loads(response.stdout)
        expected = {"en_ambas": pairs, "solo_posterior": new,
                    "no_observados_en_posterior": absent, "indeterminados": unknown}
        self.assertEqual(document["recuentos"], expected)
        self.assertEqual(response.returncode, code)
        self.assertEqual(response.stderr, "")
        text = self.cli(repo, trial, "--ci")
        self.assertEqual(text.returncode, code)
        self.assertEqual(text.stderr, "")
        for key, value in expected.items():
            self.assertIn(f"{key}: {value}", text.stdout.splitlines())
        if reason:
            self.assertEqual([item["revision"] for item in document["indeterminados"]], ["anterior", "posterior"])
            for item in document["indeterminados"]:
                self.assertIn(reason, item["motivos"])
                self.assertEqual(item["alternativas"], [1])
            self.assertIn(reason, text.stdout)
        return document

    def test_java_guard_inversion_requires_adjudication(self):
        path = "Tarifa.java"
        body = ("class Tarifa {\n"
                "  int liquidar(boolean mayorista, int saldo) {\n"
                "    if (mayorista) {\n"
                "      int factor = 2;\n"
                "      int bruto = saldo * factor;\n"
                "      return bruto - 10;\n"
                "    }\n"
                "    return saldo;\n"
                "  }\n"
                "}\n")
        impact = "El cálculo descuenta 10 aunque el saldo no cubra el cargo."
        old = {"files": {path: body}, "findings": [[path, 6, impact]]}
        with self.subTest("inverted"):
            new = {"files": {path: body.replace("if (mayorista)", "if (!mayorista)")},
                   "findings": [[path, 6, impact]]}
            repo, trial = self.make("inverted-guard", old, new)
            self.assert_ci_result(repo, trial, 2, unknown=2, reason="contexto_de_bloque_distinto")
        with self.subTest("unchanged guard after insertion"):
            new = {"files": {path: "// Nueva cabecera con llaves: } {\n\n" + body},
                   "findings": [[path, 8, impact]]}
            repo, trial = self.make("shifted-guard", old, new)
            doc = self.assert_ci_result(repo, trial, 0, pairs=1)
            pair, = doc["en_ambas"]
            self.assertEqual((pair["anterior"]["linea"], pair["posterior"]["linea"]), (6, 8))

    def test_quoted_path_spaces_are_significant(self):
        source = "def rutas():\n    return ['registro diario.csv', 'registro  diario.csv']\n"
        older_impact = 'El validador omite "registro diario.csv".'
        later_impact = 'El validador omite "registro  diario.csv".'
        old = report([[FILE, 2, older_impact]], source)
        with self.subTest("different filenames"):
            repo, trial = self.make("distinct-quotes", old, report([[FILE, 2, later_impact]], source))
            doc = self.assert_ci_result(repo, trial, 2, unknown=2, reason="mensaje_distinto_en_misma_linea")
            self.assertEqual([item["hallazgo"]["impacto"] for item in doc["indeterminados"]],
                             [older_impact, later_impact])
        with self.subTest("same filename"):
            repo, trial = self.make("same-quote", old, old)
            self.assert_ci_result(repo, trial, 0, pairs=1)
        with self.subTest("Markdown code span"):
            quoted_old = report([[FILE, 2, older_impact.replace('"', "``")]], source)
            quoted_new = report([[FILE, 2, later_impact.replace('"', "``")]], source)
            repo, trial = self.make("markdown-quote", quoted_old, quoted_new)
            self.assert_ci_result(repo, trial, 2, unknown=2, reason="mensaje_distinto_en_misma_linea")

    def test_rewritten_line_with_paraphrase_requires_adjudication(self):
        before = "def media(total, cantidad):\n    # La media solo usa el acumulado.\n    return total / cantidad\n"
        after = "def media(acumulado, número):\n    # La media solo usa el acumulado.\n    return acumulado / número\n"
        old = report([[FILE, 3, "Con cantidad igual a cero se lanza una división por cero."]], before)
        new = report([[FILE, 3, "Un denominador nulo hace que el promedio falle."]], after)
        with self.subTest("same replacement slot"):
            repo, trial = self.make("rewritten-citation", old, new)
            for side, check in (("older", "Llamar a media con cantidad cero."),
                                ("later", "Invocar media con número igual a cero.")):
                summary = trial / side / "resultado.json"
                data = json.loads(summary.read_bytes())
                data["respuesta"]["hallazgos"][0]["comprobacion"] = check
                summary.write_bytes(review_diff.json_bytes(data))
                (trial / side / "revisor/respuesta_original.json").write_bytes(
                    review_diff.json_bytes(data["respuesta"]))
            self.assert_ci_result(repo, trial, 2, unknown=2, reason="linea_y_mensaje_reescritos_en_mismo_tramo")
        with self.subTest("new observation on an added line"):
            source = before + "\nlimite = -1\n"
            new = report([[FILE, 3, old["findings"][0][2]], [FILE, 5, "El límite nuevo es negativo."]], source)
            repo, trial = self.make("genuinely-new", old, new)
            doc = self.assert_ci_result(repo, trial, 1, pairs=1, new=1)
            self.assertEqual([item["linea"] for item in doc["solo_posterior"]], [5])
        with self.subTest("new line beside a separate rewrite"):
            footer = "\ndef formato():\n    return 'local'\n"
            previous = report(old["findings"], before + footer)
            current = report([[FILE, 3, "Un denominador nulo hace que el promedio falle."],
                              [FILE, 6, "El límite nuevo es negativo."]],
                             after + footer.replace("    return", "    limite = -1\n    return"))
            repo, trial = self.make("new-separated-from-rewrite", previous, current)
            doc = self.assert_ci_result(repo, trial, 2, new=1, unknown=2,
                                        reason="linea_y_mensaje_reescritos_en_mismo_tramo")
            self.assertEqual([item["linea"] for item in doc["solo_posterior"]], [6])
        with self.subTest("different operation at the replacement"):
            source = before.replace("return total / cantidad", "return cached_total")
            new = report([[FILE, 3, "El valor en caché puede estar obsoleto."]], source)
            repo, trial = self.make("different-operation", old, new)
            self.assert_ci_result(repo, trial, 1, new=1, absent=1)


if __name__ == "__main__":
    unittest.main()
