import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from code_review_orchestrator.saved_reviews import comparison
from case_evidence import snapshot_tree
from evals.compare_review_runs.evaluate import CASES, evaluate
from evals.compare_review_runs.fixtures import build_cases
from evals.compare_review_runs.stress import ADVANCED, advanced_case
from examples.compare_review_runs.demo import simulated_review
from code_review_orchestrator.diff_review import review_diff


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

    def cli(self, repo, trial, *extra, text=True):
        return subprocess.run([sys.executable, "-B", "-m", "code_review_orchestrator", "compare", "--repo", str(repo),
                               "--anterior", str(trial / "older"), "--posterior", str(trial / "later"), *extra],
                              text=text, capture_output=True, check=False, timeout=15)

    def set_finding_fields(self, trial, side, **fields):
        summary = trial / side / "resultado.json"
        data = json.loads(summary.read_bytes())
        data["respuesta"]["hallazgos"][0].update(fields)
        summary.write_bytes(review_diff.json_bytes(data))
        (trial / side / "revisor/respuesta_original.json").write_bytes(
            review_diff.json_bytes(data["respuesta"]))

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
                markdown = self.cli(repo, trial, "--ci", "--format", "markdown")
                self.assertEqual((text.returncode, data.returncode, markdown.returncode),
                                 (code, code, code), markdown.stderr or data.stderr)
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

    def test_markdown_demo_matches_json_classifications(self):
        command = [sys.executable, "-B", str(ROOT / "examples/compare_review_runs/demo.py"), "--resumen-pr"]
        markdown = subprocess.run(command, capture_output=True, text=True, check=True, timeout=15)
        structured = subprocess.run([*command, "--format", "json"], capture_output=True, text=True, check=True,
                                    timeout=15)
        data = json.loads(structured.stdout)
        _, new, doubts, gaps = markdown.stdout.split("## ")
        hit, = data["solo_posterior"]
        self.assertIn(f'`{hit["archivo"]}`:{hit["linea"]} (candidato) · `{hit["impacto"]}`', new)
        self.assertEqual(new.count("\n- "), 1)
        self.assertEqual(doubts.count("\n- "), 2)
        for row in data["indeterminados"]:
            self.assertIn(f'Revisión {row["revision"]} · `{row["hallazgo"]["impacto"]}`', doubts)
        gap, = data["alcance"]["sin_equivalente_posterior"]
        self.assertEqual(gaps.count("\n- "), 1)
        self.assertEqual(gap["motivo"], "archivo_fuera_de_alcance")
        self.assertIn(f'`{gap["archivo"]}` (candidato) · Registrado en la revisión anterior · '
                      "fuera del alcance de la revisión posterior (lado candidato).", gaps)
        self.assertEqual(markdown.stderr, "")

    def test_markdown_treats_report_content_as_literal(self):
        name = "café `` final.py"
        impact = "`divisor`\n## [enlace](https://example.invalid) <b>HTML</b> @equipo"
        repo, trial = self.make("literal", {"files": {name: BODY}, "findings": []},
                                {"files": {name: BODY}, "findings": [[name, 2, impact]]})
        process = self.cli(repo, trial, "--format", "markdown", "--ci")
        self.assertEqual(process.returncode, 1, process.stderr)
        self.assertEqual(process.stderr, "")
        self.assertIn("- ```café `` final.py```:2 (candidato) · "
                      "`` `divisor` ## [enlace](https://example.invalid) <b>HTML</b> @equipo ``", process.stdout)
        self.assertNotIn("\n## [enlace]", process.stdout)
        self.assertNotIn(str(trial), process.stdout)

    def test_markdown_distinguishes_line_separators_in_paths(self):
        for separator, marker in (("\u2028", "<U+2028>"), ("\u2029", "<U+2029>")):
            with self.subTest(marker=marker):
                paths = {
                    f"parte{separator}final.py": (f"parte{marker}final.py", "Revisar el total."),
                    "parte final.py": ("parte final.py", "Revisar la media."),
                    f"parte{marker}final.py": (f"parte\\{marker}final.py", "Revisar el saldo."),
                }
                files = dict.fromkeys(paths, BODY)
                hits = [[path, 2, message] for path, (_, message) in paths.items()]
                repo, trial = self.make(f"separator-{ord(separator)}", {"files": files, "findings": []},
                                        {"files": files, "findings": hits})
                structured = self.cli(repo, trial, "--format", "json", "--ci")
                markdown = self.cli(repo, trial, "--format", "markdown", "--ci")
                self.assertEqual(structured.returncode, 1, structured.stderr)
                self.assertEqual(markdown.returncode, 1, markdown.stderr)
                new = json.loads(structured.stdout)["solo_posterior"]
                self.assertCountEqual([[hit["archivo"], hit["linea"], hit["impacto"]] for hit in new], hits)
                section = markdown.stdout.split("## Hallazgos nuevos\n\n")[1].split("\n\n## Dudas pendientes")[0]
                self.assertCountEqual(section.splitlines(), [
                    f'- `{paths[hit["archivo"]][0]}`:{hit["linea"]} ({hit["lado"]}) · `{hit["impacto"]}`'
                    for hit in new])

    def test_markdown_distinguishes_incomplete_report_from_excluded_route(self):
        repo, trial = self.make("incomplete", report([HIT]), report([], incomplete=True))
        process = self.cli(repo, trial, "--format", "markdown")
        self.assertEqual(process.returncode, 2, process.stderr)
        self.assertEqual(process.stderr, "")
        self.assertIn("**Revisión posterior** · Informe incompleto. Se desconoce el número de hallazgos.",
                      process.stdout)
        self.assertIn("falta el informe completo de la revisión posterior.", process.stdout)
        self.assertIn("La cobertura queda sin determinar", process.stdout)
        self.assertNotIn("fuera del alcance", process.stdout)

    def test_markdown_distinguishes_absent_route_from_excluded_route(self):
        other_file = "other.py"
        repo, trial = self.make("removed", report([HIT]), {"files": {other_file: "OTHER = 99\n"}, "findings": []})
        process = self.cli(repo, trial, "--format", "markdown", "--ci")
        self.assertEqual(process.returncode, 2, process.stderr)
        for path, present, missing in ((FILE, "anterior", "posterior"), (other_file, "posterior", "anterior")):
            self.assertIn(f'- `{path}` (candidato) · Registrado en la revisión {present} · '
                          f'la ruta no figura en el commit correspondiente de la revisión {missing}.', process.stdout)
        self.assertNotIn("fuera del alcance", process.stdout)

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
        text = self.cli(repo, trial, "--ci")
        document = json.loads(response.stdout)
        expected = {"en_ambas": pairs, "solo_posterior": new,
                    "no_observados_en_posterior": absent, "indeterminados": unknown}
        self.assertEqual(document["recuentos"], expected)
        self.assertEqual(response.returncode, code)
        self.assertEqual(response.stderr, "")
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

    def test_java_else_on_cited_line_uses_changed_guard(self):
        path = "Tarifa.java"
        before = ("class Tarifa {\n"
                  "    int liquidar(boolean comercial, int saldo) {\n"
                  "        if (comercial) { return saldo; }\n"
                  "        // Aplicar la tarifa alternativa.\n"
                  "        else { return saldo - 10; }\n"
                  "    }\n"
                  "}\n")
        after = before.replace("if (comercial)", "if (!comercial)")
        impact = "El descuento puede dar un importe negativo."
        old = {"files": {path: before}, "findings": [[path, 5, impact]]}
        new = {"files": {path: after}, "findings": [[path, 5, impact]]}
        repo, trial = self.make("inline-else", old, new)
        document = self.assert_ci_result(repo, trial, 2, unknown=2, reason="contexto_de_bloque_distinto")
        self.assertEqual([(item["hallazgo"]["linea"], item["hallazgo"]["impacto"])
                          for item in document["indeterminados"]], [(5, impact), (5, impact)])

    def test_python_floor_division_to_cache_preserves_novelty(self):
        before = ("def media(total, cantidad, cache):\n"
                  "    # Se calcula la media del lote.\n"
                  "    return total // cantidad\n")
        after = before.replace("return total // cantidad", "return cache")
        earlier = "Una cantidad cero lanza una división por cero."
        later = "La media devuelve un valor de caché obsoleto."
        repo, trial = self.make("floor-to-cache", report([[FILE, 3, earlier]], before),
                                report([[FILE, 3, later]], after))
        document = self.assert_ci_result(repo, trial, 1, new=1, absent=1)
        self.assertEqual([(item["linea"], item["impacto"], item["evidencia"].strip())
                          for item in document["solo_posterior"]], [(3, later, "return cache")])
        self.assertEqual([(item["linea"], item["impacto"], item["evidencia"].strip())
                          for item in document["no_observados_en_posterior"]],
                         [(3, earlier, "return total // cantidad")])

    def test_java_nested_else_uses_its_own_if_and_ignores_literals(self):
        path = "Tarifa.java"
        before = ("class Tarifa {\n"
                  "    int liquidar(boolean comercial, boolean vip, int saldo) {\n"
                  "        if (comercial) {\n"
                  "            if (vip) { saldo += 3; } else { saldo += 2; }\n"
                  "        } else {\n"
                  '            String ejemplo = "else } {";\n'
                  "            /* Si aparece } else { aquí, sigue siendo texto. */\n"
                  "            return saldo - 10;\n"
                  "        }\n"
                  "        return saldo;\n"
                  "    }\n"
                  "}\n")
        impact = "El descuento puede dar un importe negativo."
        old = {"files": {path: before}, "findings": [[path, 8, impact]]}
        for label, after, line, changed in (
                ("outer-guard", before.replace("if (comercial)", "if (!comercial)"), 8, True),
                ("neighbor-guard", before.replace("if (vip)", "if (!vip)")
                 .replace("            if (!vip)", "            // Cambia solo esta guarda.\n            if (!vip)"), 9, False),
                ("shifted-else", before.replace("        if (comercial)", "\n        if (comercial)"), 9, False),
                ("edited-literal", before.replace("else } {", "else { { {"), 8, False)):
            with self.subTest(label):
                new = {"files": {path: after}, "findings": [[path, line, impact]]}
                repo, trial = self.make(label, old, new)
                if changed:
                    self.assert_ci_result(repo, trial, 2, unknown=2, reason="contexto_de_bloque_distinto")
                else:
                    document = self.assert_ci_result(repo, trial, 0, pairs=1)
                    pair, = document["en_ambas"]
                    self.assertEqual((pair["anterior"]["linea"], pair["posterior"]["linea"]), (8, line))
                    self.assertIn("linea_literal_con_contexto_unico", pair["motivos"])

    def test_java_citation_can_disambiguate_statements_on_one_line(self):
        path = "Tarifa.java"
        before = ("class Tarifa {\n"
                  "    int liquidar(boolean comercial, int saldo) {\n"
                  "        if (comercial) { saldo++; }\n"
                  "        // Conservar un ancla literal.\n"
                  "        else { saldo -= 10; } saldo *= 2;\n"
                  "        return saldo;\n"
                  "    }\n"
                  "}\n")
        after = before.replace("if (comercial)", "if (!comercial)")
        impact = "El cálculo puede dar un importe negativo."
        old = {"files": {path: before}, "findings": [[path, 5, impact]]}
        new = {"files": {path: after}, "findings": [[path, 5, impact]]}
        for label, evidence, uncertain in (("whole-line", None, True),
                                          ("guarded", "saldo -= 10;", True),
                                          ("repeated", "saldo", True),
                                          ("unguarded", "saldo *= 2;", False)):
            with self.subTest(label):
                repo, trial = self.make(label, old, new)
                if evidence:
                    for side in ("older", "later"):
                        self.set_finding_fields(trial, side, evidencia=evidence)
                if uncertain:
                    self.assert_ci_result(repo, trial, 2, unknown=2, reason="contexto_de_bloque_distinto")
                else:
                    document = self.assert_ci_result(repo, trial, 0, pairs=1)
                    pair, = document["en_ambas"]
                    self.assertEqual([pair[side]["evidencia"] for side in ("anterior", "posterior")],
                                     [evidence, evidence])

    def test_java_else_keyword_is_subject_to_the_if_guard(self):
        path = "Tarifa.java"
        before = ("class Tarifa {\n"
                  "    int liquidar(boolean comercial, int saldo) {\n"
                  "        if (comercial) { return saldo; }\n"
                  "        // Conservar un ancla literal.\n"
                  "        else {\n"
                  "            return saldo - 10;\n"
                  "        }\n"
                  "    }\n"
                  "}\n")
        after = before.replace("if (comercial)", "if (!comercial)")
        hit = [[path, 5, "Toda la rama alternativa aplica el descuento."]]
        repo, trial = self.make("else-keyword", {"files": {path: before}, "findings": hit},
                                {"files": {path: after}, "findings": hit})
        for side in ("older", "later"):
            self.set_finding_fields(trial, side, evidencia="else")
        self.assert_ci_result(repo, trial, 2, unknown=2, reason="contexto_de_bloque_distinto")

    def test_java_block_inside_parenthesized_guard_does_not_erase_the_guard(self):
        path = "Tarifa.java"
        before = ("class Tarifa {\n"
                  "    int liquidar(boolean comercial, int saldo) {\n"
                  "        if (comercial && permitir(() -> {\n"
                  "            return true;\n"
                  "        })) {\n"
                  "            return saldo;\n"
                  "        } else {\n"
                  "            // Conservar un ancla literal.\n"
                  "            return saldo - 10;\n"
                  "        }\n"
                  "    }\n"
                  "    boolean permitir(java.util.function.BooleanSupplier regla) {\n"
                  "        return regla.getAsBoolean();\n"
                  "    }\n"
                  "}\n")
        hit = [[path, 9, "El descuento puede dar un importe negativo."]]
        for label, after in (("lambda-prefix", before.replace("if (comercial", "if (!comercial")),
                             ("lambda-body", before.replace("return true", "return false"))):
            with self.subTest(label):
                repo, trial = self.make(label, {"files": {path: before}, "findings": hit},
                                        {"files": {path: after}, "findings": hit})
                self.assert_ci_result(repo, trial, 2, unknown=2, reason="contexto_de_bloque_distinto")
        chain = before.replace("if (comercial && permitir", "if (comercial) { return saldo; } else if (permitir")
        repo, trial = self.make("lambda-else-if", {"files": {path: chain}, "findings": hit},
                                {"files": {path: chain.replace("if (comercial)", "if (!comercial)")}, "findings": hit})
        self.assert_ci_result(repo, trial, 2, unknown=2, reason="contexto_de_bloque_distinto")

    def test_java_else_without_a_verified_if_block_stays_open(self):
        path = "Tarifa.java"
        before = ("class Tarifa {\n"
                  "    int liquidar(boolean comercial, int saldo) {\n"
                  "        if (comercial) return saldo;\n"
                  "        else {\n"
                  "            // Conservar un ancla literal.\n"
                  "            return saldo - 10;\n"
                  "        }\n"
                  "    }\n"
                  "}\n")
        hit = [[path, 6, "El descuento puede dar un importe negativo."]]
        repo, trial = self.make("unverified-if", {"files": {path: before}, "findings": hit},
                                {"files": {path: before.replace("if (comercial)", "if (!comercial)")}, "findings": hit})
        self.assert_ci_result(repo, trial, 2, unknown=2, reason="contexto_de_bloque_no_confirmado")

    def test_python_rewrite_uses_the_context_of_a_multiline_literal(self):
        before = ('def etiqueta(a, b):\n'
                  '    # Ancla del cálculo.\n'
                  '    return """etiqueta\n'
                  '    // #""" + str(a // b)\n')
        earlier = "La división falla para un divisor cero."
        later = "El divisor nulo impide generar la etiqueta."
        for label, expr, uncertain in (("multiline-renamed", "total // cantidad", True),
                                       ("multiline-operator", "total / cantidad", False)):
            with self.subTest(label):
                after = before.replace("etiqueta(a, b)", "etiqueta(total, cantidad)").replace("a // b", expr)
                repo, trial = self.make(label, report([[FILE, 4, earlier]], before),
                                        report([[FILE, 4, later]], after))
                if uncertain:
                    self.assert_ci_result(repo, trial, 2, unknown=2,
                                          reason="linea_y_mensaje_reescritos_en_mismo_tramo")
                else:
                    document = self.assert_ci_result(repo, trial, 1, new=1, absent=1)
                    self.assertEqual([item["impacto"] for item in document["solo_posterior"]], [later])

    def test_rewrite_shapes_distinguish_operators_literals_and_comments(self):
        variants = (
            ("python-renamed", ".py", "return a // b", "return total // cantidad", True),
            ("python-comments", ".py", "return a // b # original", "return total // cantidad # editado", True),
            ("python-literal-and-operator", ".py", 'return ("// #", a // b)', 'return ("// #", total / cantidad)', False),
            ("python-literal-spaces", ".py", 'return ("// #", a // b)', 'return ("//  #", total // cantidad)', False),
            ("python-operators", ".py", "return a // b", "return total / cantidad", False),
            ("java-comments", ".java", "return a / b; // original", "return total / cantidad; // editado", True),
            ("cpp-comments", ".cpp", "return a / b; // original", "return total / cantidad; // editado", True),
        )
        for label, extension, old_line, new_line, uncertain in variants:
            with self.subTest(label):
                path = "Media" + extension
                if extension == ".py":
                    before = f"def media(a, b):\n    # Ancla del cálculo.\n    {old_line}\n"
                    line = 3
                else:
                    before = ("class Media {\n"
                              "  int media(int a, int b) {\n"
                              "    // Ancla del cálculo.\n"
                              f"    {old_line}\n"
                              "  }\n"
                              "};\n")
                    line = 4
                after = before.replace(old_line, new_line)
                older = "La cantidad cero hace fallar este cálculo."
                later = "El cálculo tiene una precondición sin comprobar."
                repo, trial = self.make(label, {"files": {path: before}, "findings": [[path, line, older]]},
                                        {"files": {path: after}, "findings": [[path, line, later]]})
                if uncertain:
                    self.assert_ci_result(repo, trial, 2, unknown=2,
                                          reason="linea_y_mensaje_reescritos_en_mismo_tramo")
                else:
                    document = self.assert_ci_result(repo, trial, 1, new=1, absent=1)
                    self.assertEqual([item["impacto"] for item in document["solo_posterior"]], [later])

    def test_persistent_ambiguous_and_new_findings_preserve_their_identities(self):
        before = ("def media(a, b):\n"
                  "    # Ancla del cálculo.\n"
                  "    return a // b\n\n"
                  "def tarifa(saldo):\n"
                  "    cargo = 10\n"
                  "    return saldo - cargo\n"
                  "    # Fin de tarifa.\n\n"
                  "def formato():\n"
                  "    return 'local'\n")
        after = (before.replace("a // b", "total // cantidad").replace("media(a, b)", "media(total, cantidad)")
                 .replace("def tarifa", "# Calcular el cargo.\ndef tarifa")
                 .replace("    return 'local'", "    limite = -1\n    return 'local'"))
        persistent = "El cargo puede dejar un saldo negativo."
        earlier = "La cantidad cero hace fallar la división."
        paraphrase = "Un divisor nulo impide calcular la media."
        novelty = "El límite nuevo se inicializa a un valor negativo."
        old_hits = [[FILE, 3, earlier], [FILE, 7, persistent]]
        new_hits = [[FILE, 12, novelty], [FILE, 8, persistent], [FILE, 3, paraphrase]]
        for label in ("mixed", "reordered", "without-ambiguity"):
            with self.subTest(label):
                left, right = old_hits, new_hits
                uncertain = label != "without-ambiguity"
                if label == "reordered":
                    left, right = old_hits[::-1], new_hits[::-1]
                elif not uncertain:
                    left, right = old_hits[1:], new_hits[:2]
                repo, trial = self.make(label, report(left, before), report(right, after))
                document = self.assert_ci_result(repo, trial, 2 if uncertain else 1, pairs=1, new=1,
                                                unknown=2 if uncertain else 0)
                pair, = document["en_ambas"]
                self.assertEqual([(pair[side]["linea"], pair[side]["impacto"]) for side in ("anterior", "posterior")],
                                 [(7, persistent), (8, persistent)])
                self.assertEqual(pair["motivos"],
                                 ["misma_ruta", "linea_literal_con_contexto_unico", "mismo_impacto_y_comprobacion"])
                self.assertEqual([(hit["linea"], hit["impacto"]) for hit in document["solo_posterior"]],
                                 [(12, novelty)])
                if uncertain:
                    self.assertEqual([(item["revision"], item["hallazgo"]["impacto"], item["alternativas"])
                                      for item in document["indeterminados"]],
                                     [("anterior", earlier, [right.index(new_hits[2]) + 1]),
                                      ("posterior", paraphrase, [left.index(old_hits[0]) + 1])])
                    self.assertTrue(all(item["motivos"] == ["linea_y_mensaje_reescritos_en_mismo_tramo"]
                                        for item in document["indeterminados"]))
                outputs = [self.cli(repo, trial, "--ci", "--format", "json", text=False) for _ in range(2)]
                self.assertEqual(outputs[0].stdout, outputs[1].stdout)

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
                self.set_finding_fields(trial, side, comprobacion=check)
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
