"""Small examples and end-to-end checks for the synthetic holdout replay."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
from io import StringIO
from itertools import combinations
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from evals.review_scope import data, metrics
from evals.review_scope.__main__ import main, render


def question(gold, selected, pool=(0, 1, 2, 3), extra=(), feasible=True):
    return dict(required=list(gold), extra=list(extra), kind="yes", feasible=feasible,
                parts=[list(gold)], rankings={"turns": list(pool)},
                selected={"greedy": list(selected)})


def decision(gold, output):
    return dict(required=list(gold), kind="positive" if gold else "absent",
                rankings={"B5": [0, 1, 2]}, emitted={"C0": list(output)})


class TestMetrics(unittest.TestCase):
    def test_one_file_complete_with_surplus(self):
        scores = metrics.ranking([question([1], [0, 1, 2])], "greedy")
        self.assertEqual((scores["complete"], scores["exact"]), (1, 0))
        self.assertEqual(scores["precision_at_3"], 1 / 3)

    def test_two_files_exact_regardless_of_order(self):
        scores = metrics.ranking([question([1, 2], [2, 1])], "greedy")
        self.assertEqual((scores["complete"], scores["exact"]), (1, 1))

    def test_partial_three_is_a_selection_loss(self):
        row = question([0, 1, 3], [0, 1, 2])
        self.assertEqual(metrics.ranking([row], "greedy")["recall_at_3"], 2 / 3)
        scores = metrics.stages([row], "greedy")
        self.assertEqual((scores["selection_loss"], scores["candidate_ceiling"]), (1, 1))
        self.assertEqual(scores["successes"], 0)

    def test_missing_candidate_cannot_be_selected(self):
        scores = metrics.stages([question([4], [0, 1, 2])], "greedy")
        self.assertEqual((scores["retrieval_loss"], scores["candidate_ceiling"]), (1, 0))

    def test_material_loss_precedes_retrieval(self):
        scores = metrics.stages([question([4], [0], feasible=False)], "greedy")
        self.assertEqual((scores["physical"], scores["retrieval_loss"]), (1, 0))

    def test_distinct_path_categories_and_shared_responsibility(self):
        row = question([0, 3], [0, 1, 2], extra=[2])
        row["parts"] = [[0], [0, 3]]
        scores = metrics.stages([row], "greedy")
        self.assertEqual((scores["complementary"], scores["irrelevant"]), (1, 1))
        self.assertEqual(scores["macro_coverage"], .5)

    def test_macro_and_micro_recall(self):
        rows = [question([0], [0]), question([1, 2, 3], [0])]
        scores = metrics.ranking(rows, "greedy")
        self.assertEqual((scores["recall_at_3"], scores["micro_recall"]), (.5, .25))

    def test_macro_and_micro_precision_for_emissions(self):
        rows = [decision([0], [0]), decision([3], [0, 1, 2]), decision([0], [])]
        scores = metrics.delivery(rows, "C0")
        self.assertEqual((scores["macro_precision"], scores["micro_precision"]), (.5, .25))
        self.assertEqual(scores["macro_recall"], 1 / 3)

    def test_no_answers_no_conditional_precision(self):
        scores = metrics.delivery([decision([1], []), decision([], [])], "C0")
        self.assertEqual((scores["abstained"], scores["negative_abstentions"]), (1, 1))
        self.assertEqual(scores["recoverable_abstentions"], 1)
        self.assertIsNone(scores["micro_precision"])
        self.assertEqual(scores["positive_slots"], 0)

    def test_negative_emission_and_harmful_trim(self):
        scores = metrics.delivery([decision([0, 1], [0]), decision([], [0, 1])], "C0")
        self.assertEqual(scores["negative_rate"], 1)
        self.assertEqual(scores["negative_slots"], 2)
        self.assertEqual(scores["recoverable_trims"], 1)
        self.assertEqual(scores["micro_precision"], 1)

    def test_ceiling_against_exhaustive_set_oracle(self):
        for size in (1, 2, 3):
            for gold in combinations(range(5), size):
                pool = range(4)
                choices = list(combinations(pool, 3))
                oracle = any(set(gold) <= set(s) for s in choices)
                for s in choices:
                    score = metrics.stages([question(gold, s, pool)], "greedy")
                    self.assertEqual(score["candidate_ceiling"], int(oracle))
                    self.assertLessEqual(score["successes"], score["candidate_ceiling"])

    def test_pairing_preserves_offsetting_changes(self):
        rows = [dict(family="x", a=1, b=0), dict(family="y", a=0, b=1)]
        score = metrics.paired(rows, lambda r: r["a"] - r["b"], grouped=True)
        self.assertEqual((score["wins"], score["losses"], score["delta"]), (1, 1, 0))
        self.assertEqual(score["p_two_sided"], 1)


class TestSchema(unittest.TestCase):
    def setUp(self):
        self.row = dict(id="one", project="demo", family="inventory", kind="positive",
                        paths=["a.py", "b.py", "c.py", "plan agua.cpp", "árbol.py"],
                        required=[0], rankings={"B5": [0, 1, 2]}, invalid=[],
                        emitted={"C0": [0, 2], "C1": [0, 1, 2], "C2": [0, 1, 2],
                                 "K": [], "L": []})

    def test_legacy_filter_can_skip_and_preserve_order(self):
        data.check_row("selective", self.row)
        self.row["emitted"]["K"] = [0, 2]
        with self.assertRaises(data.DataError):
            data.check_row("selective", self.row)

    def test_irrelevant_outside_budget(self):
        before = metrics.evaluate("selective", [self.row])
        self.row["paths"].append("é.py")
        data.check_row("selective", self.row)
        self.assertEqual(before, metrics.evaluate("selective", [self.row]))

    def test_bad_indices_duplicate_paths_and_oversized_pool(self):
        for values in ([0, 0, 1], [False, 1, 2], [-1, 1, 2], [0, 1, 8], [0, 1, 2, 3]):
            with self.subTest(values=values), self.assertRaises(data.DataError):
                data.check_row("selective", dict(self.row, rankings={"B5": values}))

    def test_no_emission_without_candidates(self):
        empty = dict(self.row, kind="incompatible", paths=[], required=[],
                     rankings={"B5": []}, emitted={p: [] for p in self.row["emitted"]})
        data.check_row("selective", empty)
        empty["emitted"]["C0"] = [0]
        with self.assertRaises(data.DataError):
            data.check_row("selective", empty)

    def test_selection_must_come_from_its_own_pool(self):
        row = next(r for r in data.load("coverage")["coverage"] if len(r["paths"]) > 8)
        row["selected"]["greedy"] = [next(i for i in range(len(row["paths"]))
                                           if i not in row["rankings"]["turns"])]
        with self.assertRaisesRegex(data.DataError, "invalid selection"):
            data.check_row("coverage", row)

    def test_incomplete_observation(self):
        del self.row["emitted"]["L"]
        with self.assertRaises(data.DataError):
            data.check_row("selective", self.row)

    def test_incompatible_output(self):
        with self.assertRaises(data.DataError):
            data.check_row("selective", dict(self.row, invalid=["C0"]))

    def test_overlapping_categories_and_missing_responsibility(self):
        row = next(r for r in data.load("coverage")["coverage"] if r["kind"] == "yes")
        for change in (dict(extra=row["required"]), dict(parts=[[]]), dict(feasible=1)):
            with self.subTest(change=change), self.assertRaises(data.DataError):
                data.check_row("coverage", dict(row, **change))

    def test_duplicate_json_key(self):
        with self.assertRaises(data.DataError):
            data.decode(b'{"id":"a","id":"b"}')

    def test_duplicate_ids_even_with_matching_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = (json.dumps(self.row) + "\n").encode() * 2
            Path(tmp, "selective.jsonl").write_bytes(raw)
            spec = json.loads((data.DATA / "manifest.json").read_text())["studies"]["selective"]
            spec.update(observations=2, sha256=hashlib.sha256(raw).hexdigest())
            with self.assertRaisesRegex(data.DataError, "duplicate observation"):
                data.load_study("selective", spec, Path(tmp))

    def test_manifest_count_and_integrity_are_distinct(self):
        spec = json.loads((data.DATA / "manifest.json").read_text())["studies"]["selective"]
        with self.assertRaisesRegex(data.DataError, "counts"):
            data.load_study("selective", dict(spec, projects=1), data.DATA)
        with self.assertRaises(data.IntegrityError):
            data.load_study("selective", dict(spec, sha256="0" * 64), data.DATA)


class TestTemporaryExport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.manifest = self.folder / "manifest.json"
        self.spec = json.loads((data.DATA / "manifest.json").read_text())
        self.source = self.folder / "coverage.jsonl"
        shutil.copyfile(data.DATA / self.source.name, self.source)

    def verify(self, code, diagnostic=""):
        self.spec["studies"]["coverage"]["sha256"] = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.manifest.write_text(json.dumps(self.spec), encoding="utf-8")
        with patch("evals.review_scope.__main__.load", lambda name: data.load(name, self.folder)):
            with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                self.assertEqual(main(["--study", "coverage", "--format", "json", "--verify"]), code)
        if code:
            self.assertEqual(out.getvalue(), "")
            self.assertIn(diagnostic, err.getvalue())
            self.assertIn("review_scope:", err.getvalue())
        else:
            self.assertFalse(err.getvalue())
            self.assertTrue(json.loads(out.getvalue())["verified_only"])

    def test_nested_manifest_numbers(self):
        for number in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(number=number):
                self.spec["note"] = [{"value": number}]
                self.verify(3, "manifest.json")
        self.spec["note"] = [0, -1.25, 1e308, 10**400]
        self.verify(0)

    def test_nonfinite_or_overflowing_jsonl_number(self):
        first, rest = self.source.read_bytes().split(b"\n", 1)
        for token in (b"NaN", b"Infinity", b"-Infinity", b"1e400", b"-1e400"):
            with self.subTest(token=token):
                self.source.write_bytes(first[:-1] + b',"note":[' + token + b']}\n' + rest)
                self.verify(3, "coverage, line 1: non-finite")

    def test_natural_order_including_prefix_and_tail(self):
        self.verify(0)
        lines = self.source.read_bytes().splitlines()
        i = next(i for i, line in enumerate(lines) if len(json.loads(line)["paths"]) > 8)
        row = json.loads(lines[i])
        order = row["rankings"]["natural"]
        for j in (0, 6):
            with self.subTest(position=j):
                order[j], order[j+1] = order[j+1], order[j]
                row["selected"]["natural"] = order[:3]
                lines[i] = json.dumps(row).encode()
                self.source.write_bytes(b"\n".join(lines) + b"\n")
                self.verify(3, "natural order")
                order[j], order[j+1] = order[j+1], order[j]


class TestReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = data.load()

    def test_retrieval(self):
        scores = metrics.evaluate("retrieval", self.rows["retrieval"])
        self.assertEqual([scores["rankings"][m]["complete"] for m in ("B3-path", "B5", "pair")],
                         [21, 39, 39])
        self.assertEqual(scores["policies"]["B5_gate"]["delivered"], 19)

    def test_delivery(self):
        scores = metrics.evaluate("selective", self.rows["selective"])
        self.assertEqual(scores["rankings"]["B5"]["complete"], 72)
        for policy, expected in {"C0": (38, 21), "C2": (46, 21), "K": (18, 9),
                                 "C1": (72, 60), "L": (0, 0)}.items():
            out = scores["policies"][policy]
            self.assertEqual((out["delivered"], out["negative_answers"]), expected)

    def test_coverage_and_order_invariance(self):
        rows = self.rows["coverage"]
        result = metrics.evaluate("coverage", rows)
        self.assertEqual(result, metrics.evaluate("coverage", rows[::-1]))
        greedy = result["rankings"]["greedy"]
        self.assertEqual([greedy[k] for k in ("hits", "complementary", "irrelevant", "slots")],
                         [128, 45, 163, 336])
        self.assertEqual([greedy["by_required"][k]["complete"] for k in "123"], [28, 15, 2])
        three = greedy["by_required"]["3"]
        self.assertEqual([three[k] for k in ("retrieval_loss", "selection_loss", "physical")],
                         [24, 22, 0])
        self.assertEqual(result["rankings"]["B5"]["complete"], 33)
        pair = result["pairs"]["primary"]
        self.assertEqual([pair[k] for k in ("wins", "ties", "losses")], [1, 46, 1])
        self.assertEqual(pair["interval_95"], [-.0625, .0625])

    def test_paired_counts_use_stable_labels(self):
        result = metrics.evaluate("coverage", self.rows["coverage"])
        report = {"studies": {"coverage": result}, "verified_only": False}
        for wins, ties, losses in ((0, 47, 1), (1, 0, 47), (47, 1, 0)):
            result["pairs"]["primary"].update(wins=wins, ties=ties, losses=losses)
            self.assertIn(f"Paired | Wins {wins} | Ties {ties} | Losses {losses}", render(report))

    def test_standalone_copy_and_deterministic_json(self):
        with tempfile.TemporaryDirectory(prefix="scope copy ") as tmp:
            shutil.copytree(data.DATA.parent, Path(tmp, "evals", "review_scope"))
            cmd = [sys.executable, "-B", "-S", "-E", "-m", "evals.review_scope", "--format", "json"]
            first = subprocess.check_output(cmd, cwd=tmp)
            self.assertEqual(first, subprocess.check_output(cmd, cwd=tmp))
            self.assertEqual(set(json.loads(first)["studies"]), set(data.STUDIES))

    def test_verify_one_without_evaluating(self):
        with patch("evals.review_scope.__main__.evaluate") as score, redirect_stdout(StringIO()) as out:
            self.assertEqual(main(["--study", "retrieval", "--verify", "--format", "json"]), 0)
            score.assert_not_called()
        self.assertEqual(json.loads(out.getvalue())["studies"], {"retrieval": {"observations": 84}})

    def test_unknown_study_is_a_usage_error(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as caught:
            main(["--study", "unlisted"])
        self.assertEqual(caught.exception.code, 2)

    def test_json_errors_on_stderr(self):
        for error, code in ((OSError(), 1), (data.DataError(), 3), (data.IntegrityError(), 4)):
            with patch("evals.review_scope.__main__.load", side_effect=error):
                with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                    self.assertEqual(main(["--format", "json"]), code)
                    self.assertFalse(out.getvalue())
                    self.assertTrue(err.getvalue())
