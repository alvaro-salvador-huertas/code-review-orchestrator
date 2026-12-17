# Measurements and methods

[Case study](README.md) · [Recalculate the tables](reproduction.md) · [Decision](decision.md)

The historical CI sample, the instrumented profile and the timed local pairs
answer different questions. Only the local pairs compare runners. All times
below are in seconds unless noted.

## How close was CI to its limit?

The [CI data](data/ci.csv) cover consecutive workflow runs 113–172 from
December 1–13, 2026. All 31 pull request runs and 29 pushes to main finished
successfully on their first attempt. Each row represents one ordinary job.
Runs 173 and 174 belong to the [subsequent integration](decision.md#integration)
and are outside this sample.

| Clock | Boundaries | [Run 172](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/49138198810/job/151156758147) |
| --- | --- | ---: |
| Workflow | GitHub `updated_at − created_at` after completion, including queue and closing time | 582 |
| Ordinary job | `completed_at − started_at` for `tests`, including setup and post steps | 578 |
| Internal suite | Elapsed time in the final `Ran … tests` line | 572.805 |

Workflow duration is an approximation. GitHub reports the timestamps here
to the second. Only the job clock corresponds to the configured budget.
A separate Podman job may overlap it.

| Minimum | Median | p90 | p95 | Maximum |
| ---: | ---: | ---: | ---: | ---: |
| 329 | 405 | 530.30 | 549.15 | 578 |

These are **ordinary job seconds**. For quantile `p` we linearly interpolate
at zero-based rank `(n − 1) × p` in the sorted sample. The test corpus changed
across the series. Even for a fixed tree, the events can differ in scheduling,
runner conditions and other inputs.

We matched by the tree of the checked-out commit. In run 136 the synthetic
merge had a different tree from the PR head. Across 31 distinct tested trees,
29 had one PR and one push observation and two had only one observation.
The median absolute within-tree gap was **57 s for jobs** and **58.274 s for
unittest**. Counting all 60 as independent replications of a fixed workload
would overstate the evidence. The [history plot](README.md#why-split-the-suite-at-all)
shows observed variation. The data do not establish how often
a future job might time out. See the [budget comparison](decision.md#budget-options).

## Where the local time went

We instrumented one sequential run of the [pre-change revision](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/commit/d1db11e4c0c15848e4ab1c99c0d84c3b0ff672bb).
The [profile](data/profile.csv) measures outer test lifecycles with a monotonic
clock, including per-test setup and cleanup. Shared fixtures, discovery and
time between tests are outside the **408.195 s** denominator. The internal
suite clock read 408.269 s versus 404.996 s in an ordinary calibration run.
The difference includes run-to-run noise. We did not subtract it. An earlier
probe double-counted nested tests in its phase breakdown. We use only the
corrected profile here.

| Activity in the parent test process | Calls | Elapsed s | Share of method time |
| --- | ---: | ---: | ---: |
| Any direct subprocess | 16,387 | 316.785 | 77.61% |
| Explicit Python invocation | 2,915 | 213.413 | 52.28% |
| Git | 11,724 | 30.951 | 7.58% |
| Of which, `git init` | 530 | 1.691 | 0.41% |
| Acceptance snapshot checks | 8,289 | 22.670 | 5.55% |

The probe timed `Popen` from construction until the parent recognized exit.
An interval includes startup, work and possible delay in observing completion.
Within a case, overlapping intervals count once for each category and once in
the all-child union. The executable name identified explicit Python calls.
A script using a Python shebang could be counted as another executable.
Commands run inside child interpreters remain inside their parent intervals.

Snapshot calls check fixture state and have their own inclusive timers.
**Do not add the rows.** For example, Git already includes initialization.
Even eliminating the measured `git init` intervals entirely could recover
at most a small fraction of this profile if all other work stayed fixed.

The 34 Intelligent Review Scope cases contributed 0.314 s of method time.
Including about 0.0135 s for the shared `TestReplay` class setup brings
that estimate to roughly 0.33 s. This local observation cannot isolate
the effect of adding that evaluation on a hosted runner.

### Choosing the split

![Cumulative elapsed time by descending module cost. Seven of 58 modules account for 50.41 percent.](figures/modules.svg)

The slowest 50 cases accounted for 34.52% of method time and the slowest
109 for 55.46%. We grouped whole discovery blocks to avoid splitting
fixtures arbitrarily. V1 and V2 used these seven high-cost modules on one
side. New standalone modules went to the other side.

| Module under `tests/` | Profile seconds |
| --- | ---: |
| `test_isolated_review_project` | 45.22 |
| `test_reviewer_configuration` | 39.28 |
| `test_orchestrate_project` | 27.89 |
| `test_evaluate_review_diff` | 24.54 |
| `test_orchestrate_case` | 23.88 |
| `test_export_csv_flow` | 23.61 |
| `test_multiple_projects` | 21.34 |

That gave 180 cases in 205.78 s and 909 in about 202.42 s, using unrounded
totals. This estimates balance from a sequential profile. It says nothing
about safety when a defining module appears in separated discovery blocks.

## Local pairs

Both campaigns used CPython 3.12.3 on Ubuntu 24.04.5, an Intel Core
i7-14650HX with 24 logical CPUs and about 31 GiB of RAM. The harness
requested nice +15 and idle I/O priority, set umask 022, allowed loopback
and left `CRO_REAL_PODMAN` unset. One command ran at a time. We did not
flush OS caches or fix CPU frequency. Competing load was not controlled.

The baseline **A** was sequential discovery with `python3 -B -m unittest discover -s tests -v`. **B**
timed the local shell running the prototype's own checks and then its
two-worker suite. The primary metric was GNU `time` elapsed wall time
through command exit, recorded to 0.01 s. It includes process startup,
collection and logging. Neither mode includes Actions setup, checkout or
real Podman. The [data](data/pairs.csv) retain all five planned
pairs per campaign, alternating AB and BA. We fixed the order in advance.

| Campaign | Revision used for A | Revision used for B | Extra checks in B |
| --- | --- | --- | ---: |
| V1 | `d1db11e` | `72bf872` | 3 |
| V2 | `0c0f2ea` | `0c0f2ea` | 11 |

V1 logged HEAD but did not record worktree cleanliness per run.
V2 used a clean copy of one frozen tree with checks before and after the
series. V1 calibration and final sequential verification were separate.
An earlier [SIGINT failure](failure-analysis.md#an-interrupt-in-the-real-suite)
stopped V2 before any pairs. The restarted protocol excluded one functional
validation per mode before timing the five pairs. No timed pair was dropped,
including the slower fourth V1 pair. V3 has no valid paired measurements.

The plot and table below show all five V2 pairs in execution order.

![Five V2 pairs in execution order. Each line connects two elapsed times. A ranges from 408.23 to 415.03 seconds and B from 193.87 to 194.75.](figures/pairs.svg)

| V2 pair | A (s) | B (s) | Saved (s) | Reduction | A/B |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 408.23 | 194.13 | 214.10 | 52.45% | 2.103× |
| 2 | 411.36 | 194.07 | 217.29 | 52.82% | 2.120× |
| 3 | 410.52 | 194.07 | 216.45 | 52.73% | 2.115× |
| 4 | 410.70 | 193.87 | 216.83 | 52.80% | 2.118× |
| 5 | 415.03 | 194.75 | 220.28 | 53.08% | 2.131× |

### Comparing the pairs

For each pair compute `A − B`, `100 × (1 − B/A)` and `A/B`, then take
each column's median before rounding. Subtracting separate V2 medians
gives 216.63 s. The median paired saving is 216.83 s. The middle A and
middle B need not come from the same pair.

| Summary of five pairs | V1 | V2 |
| --- | ---: | ---: |
| Median A / B (s) | 406.69 / 193.73 | 410.70 / 194.07 |
| Median paired saving (s) | 214.39 | 216.83 |
| Median paired reduction | 52.54% | 52.80% |
| Observed reduction range | 50.19–52.72% | 52.45–53.08% |
| Median paired speedup | 2.107× | 2.118× |
| Median A / B CPU (s) | 337.03 / 307.40 | 341.54 / 306.39 |

### What the clocks can explain

For V2, B exceeded the longer worker clock by about 1.56 s at the median. Median
check time was 1.106 s, discovery 0.324 s and the coordination residual
0.034 s. We estimated that residual as internal suite time minus discovery
and the longer worker time. It includes launch skew, collection and cleanup.
The external command also pays for shell and interpreter overhead. Medians
of components need not add to the median total.

CPU seconds are GNU `time` user plus system time for the measured command,
including accounted descendants. We did not add per-worker CPU again.
V2's median paired CPU change was −10.23%. Equal test results do not imply
a fixed amount of CPU work. Two workers can also have multiple descendants
running or waiting. Wall time includes waits that can overlap. Amdahl's
fixed-work model with two identical execution slots is therefore a poor
basis for inferring a general superlinear speedup from 2.118×.

The records do not distinguish effects of scheduling, CPU frequency,
cache state or changed process work. Five alternating pairs on one machine
give a descriptive range, with only two BA pairs per version. Different
sessions and revision choices also prevent attributing the difference
between V1 and V2 to individual fixes. Neither speedup was measured on
GitHub Actions.
