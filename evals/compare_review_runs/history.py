#!/usr/bin/env python3
"""Reproduce the labelled comparison campaign on pinned local Git history."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals.compare_review_runs.evaluate import PROJECT, check_invariants, exact_baseline, expected_sets, extract, score
from case_evidence import digest, snapshot_tree
from code_review_orchestrator.saved_reviews import comparison
from evals.compare_review_runs.fixtures import write_review
from code_review_orchestrator.diff_review import review_diff


MANIFEST = Path(__file__).with_name("history.json")
ARCHIVED_TRIALS = (
    ("booking-repeated-review", "cro", "piloto-booking-01",
     "piloto-review-diff-historico-01/revisiones/caso_01/registro",
     "Two authentic reviews of the same Booking Batch diff, with differently worded criteria.", []),
    ("shiftlab-successive-prs", "shiftlab", "piloto-review-diff-historico-01/revisiones/caso_02/registro",
     "shift-lab-pr03-review-01/registro",
     "Two authentic ShiftLab reviews with different file scope and criteria.", [1]),
)


def build(repo, directory, entry):
    materials = review_diff.prepare(repo, entry["base"], entry["commit"], entry["paths"],
                                    ["Inspect the recorded behavior at the selected code lines."])
    files = {file["archivo"]: file for file in materials["archivos"]}
    observations = []
    for row in entry["observations"]:
        actual = review_diff.source_lines(files[row["path"]]["candidato"]["texto"])[row["line"] - 1]
        assert actual == row["literal"] and actual.strip(), (entry["commit"], row)
        observations.append((row["path"], row["line"], row["impact"]))
    write_review(directory, materials, observations)


def describe(repo, older, later, expected):
    assert older.findings is not None, older.error
    assert later.findings is not None, later.error
    git = comparison.LocalGit(repo)
    old_commit, new_commit = (review.commits["candidato"] for review in (older, later))
    patch = git.query("diff", "--no-ext-diff", "--no-textconv", "--no-color", old_commit, new_commit, "--",
                      *(":(literal)" + path for path in sorted(older.files.keys() | later.files.keys())))
    baseline = exact_baseline(older, later)
    result = comparison.compare(older, later, git)
    matcher = extract(result)
    return {"older": older.summary(), "later": later.summary(), "diff_sha256": digest(patch),
            "diff_bytes": len(patch), "baseline": {key: sorted(items) for key, items in baseline.items()},
            "matcher": {key: sorted(items) for key, items in matcher.items()},
            "metrics": {"baseline": score(baseline, expected), "matcher": score(matcher, expected)},
            "scope": result["alcance"],
            "decisions": [{"indice": row["hallazgo"]["indice"], "revision": row["revision"],
                           "motivos": row["motivos"]} for row in result["indeterminados"]],
            "pair_reasons": [pair["motivos"] for pair in result["en_ambas"]]}, result


def campaign(repos, root, archives=None, manifest=MANIFEST):
    historical, archived, skipped = [], [], []
    totals = {"baseline": Counter(), "matcher": Counter()}
    for case in json.loads(manifest.read_text()):
        repo = repos.get(case["repo"])
        if repo is None:
            skipped.append(case["id"])
            continue
        directory = root / case["id"]
        build(repo, directory / "older", case["older"])
        build(repo, directory / "later", case["later"])
        before = snapshot_tree(directory)
        older, later = (comparison.read_review(directory / label) for label in ("older", "later"))
        row, result = describe(repo, older, later, expected_sets(case["expected"]))
        check_invariants(directory, repo, older, later, result, before)
        for name, metrics in row["metrics"].items():
            totals[name].update(metrics)
        historical.append({"id": case["id"], "why": case["why"], "provenance": case["provenance"],
                           "expected": case["expected"], **row})
    if archives is not None:
        for name, repo_name, old, new, why, open_old in ARCHIVED_TRIALS:
            repo = repos.get(repo_name)
            if repo is None:
                skipped.append(name)
                continue
            expected = {"pairs": [], "older_only": [], "later_only": [],
                        "open_older": open_old, "open_later": []}
            paths = [archives / old, archives / new]
            before = [snapshot_tree(path) for path in paths]
            row, _ = describe(repo, *(comparison.read_review(path) for path in paths), expected_sets(expected))
            assert before == [snapshot_tree(path) for path in paths]
            archived.append({"id": name, "why": why, "provenance": "authentic_archived_reviews",
                             "expected": expected, **row})
    return {"history_size": len(historical), "archived_size": len(archived), "skipped": skipped,
            "history_totals": totals, "history": historical, "archived_trials": archived}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=PROJECT)
    parser.add_argument("--shiftlab", type=Path, help="Local ShiftLab repository (no fetch)")
    parser.add_argument("--archives", type=Path, help="Optional original directory of saved reviews")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="cro-compare-history-") as directory:
        data = campaign({"cro": args.repo, "shiftlab": args.shiftlab}, Path(directory), args.archives, args.manifest)
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
