# Decision record · Keep sequential discovery

**Accepted on December 16, 2026** in [PR #82](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/82).
This record describes that decision at integration time.

[Case study](README.md) · [Measurements](measurements.md) · [Counterexamples](failure-analysis.md)

## Context and constraints

A complete CI result matters more than a faster partial result. The ordinary
job had 22 seconds left on its slowest observed run. A replacement runner
would have to discover new tests, preserve failures and fixture effects,
distinguish legitimate omissions from incomplete work and respond to
cancellation. Real rootless Podman tests would remain a separate PR job.

The evidence supports two distinct conclusions. The local workload offered
substantial scope for overlap. The proposed partitions could change the
meaning of the suite. Neither conclusion predicts a hosted runner's speed.

## Budget options

For each of 60 historical jobs, subtract elapsed job seconds from the
proposed limit. The final three columns count jobs strictly below each
margin. These are nested counts on the same observations.

| Limit | Minimum margin | Median margin | <30 s | <60 s | <120 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| 10 min | 22 s | 195 s | 1 | 5 | 14 |
| 11 min | 82 s | 255 s | 0 | 0 | 5 |
| 12 min | 142 s | 315 s | 0 | 0 | 0 |

Keeping ten minutes would have bounded a stall most tightly. Every
sampled job completed under that limit. Eleven minutes would have left
at least a minute for all observed jobs. Twelve was the smallest of
these options to leave two minutes even at the observed maximum.
That reserve was an operational judgment. The data do not establish an
optimal limit or a required reliability level.

## Why stop at three prototypes?

V2 ran faster locally, but its known false successes ruled it out. V3 removed
the need for a hand-maintained module list, yet still changed import resolution and resource lifetimes.
The [examples](failure-analysis.md) challenge the runner's assumptions
even though the existing product tests agreed.

| Prototype | Runner lines | Check lines | Required checks |
| --- | ---: | ---: | ---: |
| V1 | 73 | 71 | 3 |
| V2 | 332 | 162 | 11 |
| V3 | 403 | 349 | 23 |

These are physical lines including blanks, embedded examples and, where
present, the Linux supervisor. V1 had three intended checks but no inventory
guard. The more significant cost was owning signal handling, child reaping,
result reconciliation and assumptions about CPython's internal cleanup
queues. A new Python version could change those assumptions.

A more elaborate runner or separate CI jobs could be explored under an
explicit contract for independent test groups. Neither was validated as
a replacement. Further checks on a snapshot of interpreter state alone
would still miss cleanups registered later in `setUp`.

## Decision and consequences

Keep `python3 -B -m unittest discover -s tests -v` and increase only
`jobs.tests.timeout-minutes` from 10 to 12. This preserves existing
diagnostics and avoids a new execution protocol. The suite does just as
much work. A stalled job may consume up to two extra minutes before the
configured limit intervenes. The larger budget could also delay recognition
of gradual test growth.

## Integration

The [merge commit](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/commit/0d710a3e81a041d71d045c51a9e372725f55ad76)
and the PR's synthetic merge shared tree
`46b0415afb3a312d9ab55f8658b1847955ec54cf`.
Both ordinary jobs ran 1,089 tests with 1,076 successes, 13 skips and
zero failures or errors. The 13 skipped IDs matched all 13 successful
[real integrations](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/49847288454/job/153596631130)
with `CRO_REAL_PODMAN=1`. That job retained its 15-minute limit and
ran only for the pull request.

| Event | Workflow (s) | Ordinary job (s) | unittest (s) | Margin at 720 s |
| --- | ---: | ---: | ---: | ---: |
| [PR](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/49847288454) | 577 | 571 | 563.719 | 149 s |
| [Push to main](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/49881922442) | 469 | 463 | 456.061 | 257 s |

The [workflow](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/0d710a3e81a041d71d045c51a9e372725f55ad76/.github/workflows/tests.yml#L16)
establishes the configured limit. Neither run reached 600 seconds. The
logs did not expose the runner's effective timer, and neither run exercised
the added interval. The 108-second difference between jobs on the same
tree is another observation of variability.

## When to revisit

Reconsider if ordinary jobs repeatedly approach the new limit or the
feedback delay itself becomes costly. First establish which costs have
grown. If the suite gains explicit, independently runnable groups, compare
each proposed partition with the reference on failing as well as passing
inputs. Trace fixture transitions and resource ownership. Require a clear
policy for unsupported cases and incomplete workers. Only after those
checks pass should repeated measurements on the intended runners guide
adoption.
