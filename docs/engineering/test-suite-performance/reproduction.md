# Reproducing the study

[Case study](README.md) · [Measurements](measurements.md) · [Failure analysis](failure-analysis.md)

You can rerun the fixture example and regenerate the statistics and plots
from frozen CSVs. The prototype runners and profiling tools are outside
this study.

Use CPython 3.12 and its standard library. Run the following commands
from the directory containing this file. You can copy the entire study
directory elsewhere. No credentials, network or installation are needed.

## Exercise the fixture boundary

```sh
python3 -I -B examples/fixture_boundary.py check
```

A successful check prints the following trace.

```text
reference -> enter 1, left, leave 1, middle, enter 2, right, leave 2
tearDownModule (study_fixture): RuntimeError: second teardown
verified
grouped -> enter 1, left, right, leave 1, middle
verified
```

The [checker](examples/fixture_boundary.py) starts a fresh interpreter
per order. Each creates a temporary project and calls `TestLoader.discover`.
It checks the actual method IDs, successes, fixture trace, error owner,
exception type and arguments. Any unexpected result, subprocess error or
missing verification marker makes the combined check fail. Its expected
exit is 0. To inspect the two orders separately, run these independently.

```sh
python3 -I -B examples/fixture_boundary.py reference
```

Expect **exit 1** with the verified second teardown error. Do not chain
this command to the next with `&&`.

```sh
python3 -I -B examples/fixture_boundary.py grouped
```

Expect **exit 0** with one visit to the shared module. The
[original example](failure-analysis.md#the-missing-second-teardown)
used two worker processes. This reduction isolates how filtering changes
adjacency. The example is outside the product's discovery directory.

## Recalculate and redraw

```sh
python3 -B measurements.py
python3 -B figures.py
```

Both should return 0. [Measurements](measurements.py) prints the computed
statistics. Compare them with the [reported values](measurements.md).
[Figures](figures.py) rewrites the three SVGs under `figures/` from
the same CSVs, with no external assets. Use a writable copy. The scripts
assume the supplied schemas and are not general validators of arbitrary
input.

### Data dictionary

- [ci.csv](data/ci.csv) has one successful run per row. `run` is the
  workflow sequence number. Substitute `run_id` and `job_id` in
  `actions/runs/{run_id}/job/{job_id}` under the repository URL.
  `checkout` and `tree` identify the tested commit and file tree.
  `workflow_s`, `job_s` and `unittest_s` use the three
  [CI clocks](measurements.md#how-close-was-ci-to-its-limit).
  `tests` includes skips. Individual hosted logs may expire.
- [profile.csv](data/profile.csv) retains one row per outer case in
  execution order. Method names are omitted. `module` identifies the
  defining module. `wall_us` is elapsed case time. Suffixes `_n` and
  `_us` denote call counts and microseconds. `child` covers all direct
  processes, `python` and `git` are subsets and `init` counts Git
  initializations. These durations are interval unions by case and
  category. `snapshot` sums inclusive calls. Values are rounded to the
  nearest microsecond per row. Shared class setup is outside the CSV.
- [pairs.csv](data/pairs.csv) holds the two local series. `order` gives
  the chronological order within each pair. A is sequential and B includes
  controls and two workers. All timings are seconds. For each mode,
  `wall` is elapsed time, `user` and `system` are CPU components.
  The last five fields come from V2's internal clocks. `checks` and
  `suite` are separate phases. `discovery` and the overlapping workers
  (`heavy` for the seven modules and `rest` for the others) are inside
  `suite`. Blank V1 fields mean these clocks were not exported here.

### Revision identity and limits

The public baseline is [d1db11e](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/commit/d1db11e4c0c15848e4ab1c99c0d84c3b0ff672bb).
These full local revision IDs identify the prototypes discussed in the
study. They are provenance labels only and cannot be fetched from the
public repository.

| Prototype | Local commit |
| --- | --- |
| V1 | `72bf872ca521bbdad460fc7365653d946dab9c1c` |
| V2 | `0c0f2ea90f0ea77d629f285dc9caadcec6e6fe73` |
| V3 | `2a3a7407b3aed6fd2a6983c3409bbdbcfb33dcae` |

These files support recalculation, deterministic figure generation and
an executable demonstration of one failure mechanism. They omit the
prototype launchers, profiling probes, full interval traces and other
synthetic harnesses. The summaries cannot independently authenticate the
measurements, reproduce the full campaigns or predict performance on a
different machine.
