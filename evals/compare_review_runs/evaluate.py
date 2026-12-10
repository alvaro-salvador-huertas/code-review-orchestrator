#!/usr/bin/env python3
"""Score the literal baseline and Git-aware matcher against independent labels."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from case_evidence import snapshot_tree
from code_review_orchestrator.saved_reviews import comparison
from evals.compare_review_runs.fixtures import build_cases


CASES = Path(__file__).with_name("cases.json")
GROUPS = ("pairs", "older_only", "later_only", "open_older", "open_later")


def exact_baseline(older, later):
    """Pair identical findings at the literal path, side and line, in order."""
    outcome = {name: set() for name in GROUPS}
    if older.findings is None or later.findings is None:
        outcome["open_older"].update(range(1, len(older.findings or []) + 1))
        outcome["open_later"].update(range(1, len(later.findings or []) + 1))
        return outcome
    available = dict(enumerate(later.findings, 1))
    for left_index, left in enumerate(older.findings, 1):
        right_index = next((index for index, item in available.items() if item == left), None)
        if right_index is None:
            outcome["older_only"].add(left_index)
        else:
            outcome["pairs"].add((left_index, right_index))
            del available[right_index]
    outcome["later_only"].update(available)
    return outcome


def extract(result):
    return {
        "pairs": {(pair["anterior"]["indice"], pair["posterior"]["indice"]) for pair in result["en_ambas"]},
        "older_only": {found["indice"] for found in result["no_observados_en_posterior"]},
        "later_only": {found["indice"] for found in result["solo_posterior"]},
        "open_older": {row["hallazgo"]["indice"] for row in result["indeterminados"] if row["revision"] == "anterior"},
        "open_later": {row["hallazgo"]["indice"] for row in result["indeterminados"] if row["revision"] == "posterior"},
    }


def expected_sets(label):
    return {name: set(map(tuple, values) if name == "pairs" else values) for name, values in label.items()}


def score(actual, expected):
    return {
        "correct_pairings": len(actual["pairs"] & expected["pairs"]),
        "incorrect_pairings": len(actual["pairs"] - expected["pairs"]),
        "missed_pairings": len(expected["pairs"] - actual["pairs"]),
        "correctly_open": sum(len(actual[key] & expected[key]) for key in ("open_older", "open_later")),
        "unjustifiably_closed": sum(len(expected[key] - actual[key]) for key in ("open_older", "open_later")),
        "unexpected_open": sum(len(actual[key] - expected[key]) for key in ("open_older", "open_later")),
        "exact_cases": int(actual == expected),
    }


def check_invariants(directory, repo, older, later, result, before):
    # Every validated finding must appear exactly once on its side.
    pairs = result["en_ambas"]
    for label, review, bucket in (("anterior", older, "no_observados_en_posterior"),
                                  ("posterior", later, "solo_posterior")):
        indices = ([pair[label]["indice"] for pair in pairs] + [hit["indice"] for hit in result[bucket]] +
                   [row["hallazgo"]["indice"] for row in result["indeterminados"] if row["revision"] == label])
        assert sorted(indices) == list(range(1, len(review.findings or []) + 1)), directory.name
    if older.findings is None or later.findings is None:
        assert result["estado"] == "incompleta", directory.name
        assert not any(result[name] for name in comparison.BUCKETS[:-1]), directory.name
    encoded = comparison.review_diff.json_bytes(result)
    counts = json.loads(encoded)["recuentos"]
    rendered = comparison.terminal_text(result).splitlines()
    for name in comparison.BUCKETS:
        assert f"{name}: {counts[name]}" in rendered, directory.name
    repeat = comparison.compare(older, later, comparison.LocalGit(repo))
    assert encoded == comparison.review_diff.json_bytes(repeat), directory.name
    assert before == snapshot_tree(directory), directory.name


def evaluate(cases, root, *, invariants=True):
    repo = build_cases(root, cases)
    results = []
    totals = {"baseline": Counter(), "matcher": Counter()}
    for case in cases:
        directory = root / case["id"]
        before = snapshot_tree(directory) if invariants else None
        older, later = (comparison.read_review(directory / label) for label in ("older", "later"))
        for label, review in (("older", older), ("later", later)):
            assert (review.findings is None) == case[label].get("incomplete", False), (case["id"], review.error)
        git = comparison.LocalGit(repo)
        document = comparison.compare(older, later, git)
        expected = expected_sets(case["expected"])
        baseline, matcher = exact_baseline(older, later), extract(document)
        for name, values in (("baseline", baseline), ("matcher", matcher)):
            totals[name].update(score(values, expected))
        if invariants:
            check_invariants(directory, repo, older, later, document, before)
        results.append({"id": case["id"], "expected": case["expected"],
                        "baseline": {key: sorted(value) for key, value in baseline.items()},
                        "matcher": {key: sorted(value) for key, value in matcher.items()},
                        "git_subprocesses": git.calls,
                        "matcher_exact": matcher == expected,
                        "pair_reasons": [pair["motivos"] for pair in document["en_ambas"]]})
    return {"size": len(cases), "totals": totals, "cases": results}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("tuning", "heldout", "all"), default="tuning")
    args = parser.parse_args(argv)
    cases = [case for case in json.loads(CASES.read_text())
             if args.split == "all" or case["split"] == args.split]
    with tempfile.TemporaryDirectory(prefix="cro-compare-corpus-") as directory:
        result = evaluate(cases, Path(directory) / "fixtures")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
