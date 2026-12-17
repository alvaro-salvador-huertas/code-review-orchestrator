"""Recalculate the study tables from the frozen CSV files. No benchmarks."""
import csv
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median, quantiles


DATA = Path(__file__).resolve().parent / "data"


def rows(name):
    with (DATA / f"{name}.csv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def history(runs):
    jobs = [int(r["job_s"]) for r in runs]
    trees = defaultdict(list)
    for r in runs:
        trees[r["tree"]].append(r)
    gaps, internal = [], []
    for group in trees.values():
        if len(group) == 1:
            continue
        if len(group) != 2 or {r["event"] for r in group} != {"pull_request", "push"}:
            raise ValueError("Ambiguous tree match")
        a, b = group
        gaps.append(abs(int(a["job_s"]) - int(b["job_s"])))
        internal.append(abs(float(a["unittest_s"]) - float(b["unittest_s"])))
    p = quantiles(jobs, n=100, method="inclusive")
    print(len(jobs), "jobs", Counter(r["event"] for r in runs), len(trees), "trees")
    print("Job seconds (min, median, p90, p95, max)", min(jobs), median(jobs),
          f"{p[89]:.2f}", f"{p[94]:.2f}", max(jobs))
    print(len(gaps), "matched trees, median absolute gap (job / unittest seconds)",
          median(gaps), f"{median(internal):.3f}")
    for limit in (600, 660, 720):
        margins = [limit - t for t in jobs]
        counts = [sum(t < threshold for t in margins) for threshold in (30, 60, 120)]
        print(limit, "s, min / median margin (s)", min(margins), median(margins),
              "counts below 30 / 60 / 120 s", counts)


def module_times(profile):
    times = Counter()
    for r in profile:
        times[r["module"]] += int(r["wall_us"])
    return times.most_common()


def costs(profile):
    ranked = module_times(profile)
    slow = dict(ranked[:7])
    cases = sorted((int(r["wall_us"]) for r in profile), reverse=True)
    total = sum(cases)
    print(len(cases), "cases in", len(ranked), "modules", total / 1e6, "method seconds")
    for n in (50, 109):
        print(f"Top {n} cases: {100 * sum(cases[:n]) / total:.2f}%")
    print("Top modules (s)", [(k, round(v / 1e6, 2)) for k, v in slow.items()])
    print(sum(r["module"] in slow for r in profile), "cases in top seven",
          f"{sum(slow.values()) / 1e6:.2f} s ({100 * sum(slow.values()) / total:.2f}%)")
    scope = "test_review_scope_evaluation"
    print(scope, sum(r["module"] == scope for r in profile), dict(ranked)[scope] / 1e6, "s")
    for kind in ("child", "python", "git", "init", "snapshot"):
        count = sum(int(r[kind + "_n"]) for r in profile)
        elapsed = sum(int(r[kind + "_us"]) for r in profile)
        print(f"{kind}: {count} calls, {elapsed / 1e6:.3f} s, {100 * elapsed / total:.2f}%")


def pairs(samples):
    for version in ("V1", "V2"):
        group = [r for r in samples if r["version"] == version]
        if [r["pair"] for r in group] != list("12345"):
            raise ValueError(f"Missing, duplicate or reordered pairs for {version}")
        metrics = defaultdict(list)
        for r in group:
            a, b = float(r["a_wall"]), float(r["b_wall"])
            cpu_a = float(r["a_user"]) + float(r["a_system"])
            cpu_b = float(r["b_user"]) + float(r["b_system"])
            reduction = 100 * (1 - b / a)
            print(version, r["pair"], r["order"], f"{a-b:.2f} s, {reduction:.2f}%, {a/b:.3f}x")
            metrics["A wall"].append(a)
            metrics["B wall"].append(b)
            metrics["saving"].append(a - b)
            metrics["reduction %"].append(reduction)
            metrics["speedup"].append(a / b)
            metrics["A CPU"].append(cpu_a)
            metrics["B CPU"].append(cpu_b)
            metrics["CPU change %"].append(100 * (cpu_b / cpu_a - 1))
            if version == "V2":
                longest = max(float(r["heavy"]), float(r["rest"]))
                metrics["checks"].append(float(r["checks"]))
                metrics["discovery"].append(float(r["discovery"]))
                metrics["residual"].append(float(r["suite"]) - float(r["discovery"]) - longest)
                metrics["B beyond longest worker"].append(b - longest)
        print(version, "min / median / max (seconds unless marked)")
        for key, values in metrics.items():
            print(f"{key:26} {min(values):9.4f} {median(values):9.4f} {max(values):9.4f}")
        print("Difference of medians (s)", f"{median(metrics['A wall'])-median(metrics['B wall']):.2f}")


if __name__ == "__main__":
    history(rows("ci"))
    costs(rows("profile"))
    pairs(rows("pairs"))
