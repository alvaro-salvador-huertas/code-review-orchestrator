#!/usr/bin/env python3
"""Generate labelled seeded comparisons and benchmark the supported input sizes."""

import argparse
from collections import Counter
import json
from pathlib import Path
import random
from statistics import median
import sys
import tempfile
import time

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evals.compare_review_runs.evaluate import evaluate
from code_review_orchestrator.saved_reviews import comparison
from evals.compare_review_runs.fixtures import git_fixture, materials_for, write_review


STRATEGIES = ("insert", "delete-prefix", "rename", "rename-edit", "reorder", "repeated-block",
              "scope-drop", "scope-restore", "partial-new", "partial-old", "omitted", "later-only",
              "criteria-change", "duplicate-mention", "delete-statement", "unrelated-context")
ADVANCED = ("match-guard", "java-guard", "cross-file-move", "cross-file-copy", "competing-moves",
            "changed-whitespace", "changed-side", "criterion-order")
CLAIM = "Check that the fixture computation preserves its value."


def random_case(seed):
    rand = random.Random(seed)
    strategy = STRATEGIES[seed % len(STRATEGIES)]
    tag = rand.randrange(10**7)
    name = rand.choice(("report.py", "daily  report.py", "informe café.py", "分析.py"))
    renamed = rand.choice(("updated.py", "new  report.py", "résumé.py", "结果.py"))
    note = "".join(f"# generated {rand.randrange(10**6)}\n" for _ in range(rand.randint(1, 7)))
    primary = f"def render_{tag}():\n    value = 0\n    return value\n"
    secondary = f"def summary_{tag}():\n    value = 0\n    return value + 1\n"
    helper = {"unchanged.py": "marker = True\n"}
    older_code, later_code = primary, primary
    older_rows, later_rows = [(2, "primary")], [(2, "primary")]
    old_options, new_options = {}, {}
    new_name = name
    uncertainty = False

    if strategy == "insert":
        later_code = note + primary
        later_rows = [(note.count("\n") + 2, "primary")]
    elif strategy == "delete-prefix":
        older_code = note + primary
        older_rows = [(note.count("\n") + 2, "primary")]
    elif strategy in ("rename", "rename-edit"):
        new_name = renamed
        if strategy == "rename-edit":
            # Keep enough unchanged content for Git similarity even with varying headers.
            older_code = primary + secondary
            later_code = "# renamed\n" + older_code
            later_rows = [(3, "primary")]
    elif strategy == "reorder":
        older_code, later_code = primary + secondary, secondary + primary
        older_rows = [(2, "primary"), (5, "secondary")]
        later_rows = [(2, "secondary"), (5, "primary")]
    elif strategy == "repeated-block":
        block = f"start = {tag}\na = 1\nb = 1\nvalue = 0\nc = 1\nd = 1\nend = 1\n"
        older_code, later_code = block * 2, note + block * 2
        older_rows = [(4, "primary")]
        later_rows = [(note.count("\n") + 11, "other")]
        uncertainty = True
    elif strategy in ("scope-drop", "scope-restore"):
        if strategy == "scope-drop":
            new_options = {"selected": list(helper)}
            later_rows = []
        else:
            old_options = {"selected": list(helper)}
            older_rows = []
        uncertainty = True
    elif strategy in ("partial-new", "partial-old"):
        if strategy == "partial-new":
            new_options = {"incomplete": True}
            later_rows = []
        else:
            old_options = {"incomplete": True}
            older_rows = []
        uncertainty = True
    elif strategy == "omitted":
        later_rows = []
    elif strategy == "later-only":
        older_rows = []
    elif strategy == "criteria-change":
        new_options = {"criteria": ["Check output formatting."]}
        later_rows = []
        uncertainty = True
    elif strategy == "duplicate-mention":
        older_rows.append((2, "duplicate"))
        uncertainty = True
    elif strategy == "delete-statement":
        later_code = primary.replace("    value = 0\n    return value\n", "    return 0\n")
        later_rows = []
    elif strategy == "unrelated-context":
        later_code = f"def archive_{tag}():\n    value = 0\n    archive(value)\n"
        uncertainty = True

    rand.shuffle(older_rows)
    rand.shuffle(later_rows)

    def report(path, code, rows, options):
        return {"files": {path: code, **helper},
                "findings": [[path, line, CLAIM] for line, _ in rows], **options}

    old_ids = {name: index for index, (_, name) in enumerate(older_rows, 1)}
    new_ids = {name: index for index, (_, name) in enumerate(later_rows, 1)}
    return {
        "id": f"seed-{seed}-{strategy}", "strategy": strategy,
        "older": report(name, older_code, older_rows, old_options),
        "later": report(new_name, later_code, later_rows, new_options),
        "expected": {
            "pairs": [] if uncertainty else sorted((old_ids[key], new_ids[key]) for key in old_ids.keys() & new_ids),
            "older_only": [] if uncertainty else sorted(old_ids[key] for key in old_ids.keys() - new_ids),
            "later_only": [] if uncertainty else sorted(new_ids[key] for key in new_ids.keys() - old_ids),
            "open_older": sorted(old_ids.values()) if uncertainty else [],
            "open_later": sorted(new_ids.values()) if uncertainty else [],
        },
    }


def advanced_case(seed):
    rand = random.Random(seed)
    strategy = ADVANCED[seed % len(ADVANCED)]
    tag = rand.randrange(10**7)
    a, b, c = rand.choice(("report.py", "café.py", "分析  antes.py")), "destination.py", "second destination.py"
    body = f"def render_{tag}():\n    value = 0\n    return value\n"
    earlier_files = {a: body}
    later_files = {a: body}
    old_hits, new_hits = [[a, 2, CLAIM]], [[a, 2, CLAIM]]
    pairs, old_open, new_open, latest = [(1, 1)], [], [], []
    older, later = {}, {}

    def leave_open(earlier_count, later_count):
        return [], list(range(1, earlier_count + 1)), list(range(1, later_count + 1))

    if strategy == "match-guard":
        def guarded(pattern):
            return (f"def render_{tag}(kind):\n"
                    "    match kind:\n"
                    f"        case {pattern!r}:\n"
                    "            value = 0\n"
                    "            return value\n")
        earlier_files[a], later_files[a] = guarded("ordinary"), guarded("historical")
        old_hits, new_hits = [[a, 4, CLAIM]], [[a, 4, CLAIM]]
        pairs, old_open, new_open = leave_open(1, 1)
    elif strategy == "java-guard":
        a = "Report.java"
        def guarded(condition):
            return ("class Report {\n"
                    f"    int render{tag}(boolean today, boolean yesterday) {{\n"
                    f"        if ({condition}) {{\n"
                    "            int value = 0;\n"
                    "            return value;\n"
                    "        }\n        return -1;\n    }\n}\n")
        earlier_files, later_files = {a: guarded("today")}, {a: guarded("yesterday")}
        old_hits, new_hits = [[a, 4, CLAIM]], [[a, 4, CLAIM]]
        pairs, old_open, new_open = leave_open(1, 1)
    elif strategy in ("cross-file-move", "cross-file-copy", "competing-moves"):
        earlier_files[b] = "spare = 2\n"
        later_files[b] = earlier_files[b] + "\n" + body
        if strategy == "cross-file-copy":
            new_hits = [[b, 4, CLAIM], [a, 2, CLAIM]]
            pairs, latest = [(1, 2)], [1]
        else:
            later_files[a] = "done = True\n"
            new_hits = [[b, 4, CLAIM]]
            if strategy == "competing-moves":
                earlier_files[c] = "available = 1\n"
                later_files[c] = earlier_files[c] + "\n" + body
                new_hits.insert(0, [c, 4, CLAIM])
                pairs, old_open, new_open = leave_open(1, 2)
    elif strategy == "changed-whitespace":
        later_files[a] = body.replace("    value = 0", "    value  =  0")
        pairs, old_open, new_open = leave_open(1, 1)
    elif strategy == "changed-side":
        earlier_files[a] = later_files[a] = f"# seeded {tag}\n" + body
        older["base_files"] = {a: body}
        old_hits, new_hits = [[a, 2, CLAIM, "base"]], [[a, 3, CLAIM]]
        pairs, old_open, new_open = leave_open(1, 1)
    elif strategy == "criterion-order":
        older["criteria"] = ["Check the arithmetic.", "Check the format."]
        later["criteria"] = list(reversed(older["criteria"]))

    return {
        "id": f"seed-{seed}-{strategy}", "strategy": strategy,
        "older": {"files": earlier_files, "findings": old_hits, **older},
        "later": {"files": later_files, "findings": new_hits, **later},
        "expected": {"pairs": pairs, "older_only": [], "later_only": latest,
                     "open_older": old_open, "open_later": new_open},
    }


def seeded(root, start, count, generate):
    cases = [generate(seed) for seed in range(start, start + count)]
    result = evaluate(cases, root)
    by_strategy = Counter(case["strategy"] for case in cases)
    failures = [row for row in result["cases"] if not row["matcher_exact"]]
    return {"start": start, "count": count, "strategies": by_strategy, "totals": result["totals"],
            "mismatches": failures}


def benchmark(root, repeats):
    sizes = ((1, 1, 49), (2, 1, 210), (4, 2, 490), (8, 3, 1120))
    rows = []
    for findings, file_count, lines in sizes:
        group = root / f"benchmark-{findings}"
        group.mkdir()
        repo = group / "repo.git"
        names = [f"source {index}.py" for index in range(file_count)]
        block = "a = 1\nb = 1\nc = 1\nvalue = 0\nc = 1\nb = 1\na = 1\n"
        body = block * (lines // 7)
        first = {name: "# initial\n" + body for name in names}
        second = {name: "# older\n" + body for name in names}
        third = {name: "# newer\n# shift\n" + body for name in names}
        commits = git_fixture(repo, [(first, None), (second, 1), (third, 2)])
        old_rows = [(names[index % file_count], 12 + 7 * index, CLAIM) for index in range(findings)]
        new_rows = [(path, line + 1, message) for path, line, message in reversed(old_rows)]
        for label, base, candidate, base_files, candidate_files, entries in (
                ("older", commits[1], commits[2], first, second, old_rows),
                ("later", commits[2], commits[3], second, third, new_rows)):
            materials = materials_for({"files": candidate_files}, candidate, base, base_files)
            write_review(group / label, materials, entries)
        loads, matches, calls = [], [], set()
        for _ in range(repeats):
            start = time.perf_counter()
            older, later = (comparison.read_review(group / label) for label in ("older", "later"))
            loaded = time.perf_counter()
            assert older.findings is not None, older.error
            assert later.findings is not None, later.error
            git = comparison.LocalGit(repo)
            result = comparison.compare(older, later, git)
            loads.append(loaded - start)
            matches.append(time.perf_counter() - loaded)
            calls.add(git.calls)
            assert len(result["indeterminados"]) == 2 * findings
        rows.append({"findings_per_review": findings, "files_per_review": file_count,
                     "lines_per_file": lines, "runs": repeats, "git_subprocesses": sorted(calls),
                     "median_load_ms": round(median(loads) * 1000, 3),
                     "median_match_ms": round(median(matches) * 1000, 3)})
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--count", type=int, default=1024)
    parser.add_argument("--matrix", choices=("single", "advanced"), default="single")
    parser.add_argument("--benchmark", type=int, metavar="REPETITIONS")
    args = parser.parse_args(argv)
    if args.count < 1 or args.start < 0 or (args.benchmark is not None and args.benchmark < 1):
        parser.error("Use a nonnegative seed and positive counts.")
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="cro-compare-stress-") as directory:
        root = Path(directory)
        if args.benchmark:
            output = {"benchmarks": benchmark(root, args.benchmark)}
        else:
            generate = random_case if args.matrix == "single" else advanced_case
            output = seeded(root / "cases", args.start, args.count, generate)
    output["elapsed_seconds"] = round(time.monotonic() - started, 3)
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 1 if output.get("mismatches") else 0


if __name__ == "__main__":
    raise SystemExit(main())
