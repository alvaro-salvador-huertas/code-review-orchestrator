# Why we kept the test suite sequential

In GitHub Actions run 172 on `main`, the [ordinary test job](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/49138198810/job/151156758147)
took **578 seconds**, leaving 22 seconds under the ten-minute limit.
Code Review Orchestrator relies on these tests to
check how it evaluates proposed changes, from running Python projects to
reporting partial failures. A timeout would leave maintainers without a
complete result.

Two local workers cut elapsed time by a median **52.80%** in five paired
comparisons of our second prototype, V2. All 1,089 outcomes in the standard
suite matched, including skips. Then a three-test example exposed a problem.
The sequential runner and V2 both passed all three methods. Only the
sequential runner reported an error during cleanup.

We discarded all three prototypes. [PR #82](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/82) kept sequential
`unittest` discovery and raised the ordinary job limit to twelve minutes.
The change bought two minutes of headroom. It left the work itself unchanged.

## Three passing tests and a failed run

Module A counts visits in `setUpModule`. Its `tearDownModule` raises
`RuntimeError` on the second visit. Two files import different test classes
from A, with a test from module B between them in discovery order. We can
isolate the effect of grouping by running the same methods in two orders,
each in a fresh process.

| Order | What happens in A | Method results | Suite exit |
| --- | --- | --- | --- |
| A · B · A | Enter, leave, enter, **second leave raises** | 3 OK | 1 |
| A · A · B | Enter, leave once | 3 OK | 0 |

Python's `unittest` manages module fixtures as it moves between tests.
V2 put both A cases on one worker and B on another. Removing B from
A's worker turned two visits into one.
There was no longer a second teardown to report. Even a perfect record
of which methods passed would miss that change.

Run the [small example](examples/fixture_boundary.py) from this directory
with Python 3.12. It uses the standard library and runs offline.

```sh
python3 -I -B examples/fixture_boundary.py check
```

The checker verifies both traces and outcomes, including the deliberate
error. The [failure analysis](failure-analysis.md) explains why V2 missed the
second teardown error.

## Why split the suite at all?

![Sixty successful ordinary jobs. Times range from 329 to 578 seconds under a 600-second limit.](figures/ci.svg)

The final job was the slowest of the 60. In 29 comparisons of a pull
request and a push that checked out identical Git trees, the median absolute
gap was 57 seconds. That was larger than the remaining budget on the last
run. The sample contained **no timeouts**. It gave us a reason to examine
the margin, without telling us how often a future job would exceed it.

A local profile gave us a way to divide the work. Direct child processes
were active or awaiting collection during roughly 78% of measured method
time. Many tests run a CLI or build real Git repositories. Removing those
calls could remove the behavior under test. Instead, we tried running
independent groups concurrently. Seven modules with just 180 cases
accounted for about as much elapsed time as the other 909 cases combined.

## What each prototype missed

| Local prototype | Approach | Evidence against adoption |
| --- | --- | --- |
| V1 | Discover twice and keep complementary groups. Median reduction of 52.54%. | Separate imports could disagree. Each process could discard the evidence the other needed. |
| V2 | Discover once, fork two workers and verify their completion records. Median reduction of 52.80%. | Grouping changed fixture boundaries. The runner could also hide a project module. |
| V3 | Split at a contiguous boundary and fall back to one group when necessary. No valid paired benchmark. | Import state could still turn a failure into success. A resource acquired once could be closed twice. |

The incorrect successes came from **local synthetic tests of the prototypes**.
None of these launchers ran in public CI. The experiments show why checking
the current suite alone was too weak an acceptance test for a runner that
would also have to handle future changes.

## What shipped

[The integrated diff](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/82/files)
changed only `jobs.tests.timeout-minutes` from 10 to 12. The two jobs that
validated the change on the same Git tree took 571 seconds on the PR and
463 seconds on main. Both fit under the old limit. The difference between
them gives us no reason to credit the timeout change with a speedup.

For a future change to how tests run, a useful first question is **which
events can this partition remove, repeat or move?** Check discovery,
fixture transitions, cleanup ownership and worker completion before
interpreting the stopwatch.

- [Measurements and methods](measurements.md) covers the clocks, the split and all ten local pairs.
- [Failure analysis](failure-analysis.md) follows the counterexamples through the three designs.
- [Decision record](decision.md) compares alternatives and identifies when to revisit the choice.
- [Offline checks and recalculation](reproduction.md) explains the CSV files, plots and offline checks.

Codex assisted with the prototypes, profiling, counterexamples, automated
reviews and documentation. These checks do not constitute independent
human review. The project maintainer chose to retain the sequential runner.
