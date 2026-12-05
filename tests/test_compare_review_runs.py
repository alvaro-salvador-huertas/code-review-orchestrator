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


if __name__ == "__main__":
    unittest.main()
