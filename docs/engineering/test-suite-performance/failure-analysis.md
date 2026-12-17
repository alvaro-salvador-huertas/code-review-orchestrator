# When three passing methods produce a failed suite

[Case study](README.md) · [Run the example](reproduction.md#exercise-the-fixture-boundary) · [Decision](decision.md)

The reference was the repository's existing sequential `unittest` command.
A false success here means a local prototype returned zero on an input
the reference rejected. Other findings concern missed work, spurious
failures or changes in observable side effects. These are different defects.
Except for the interrupt regression identified below, the counterexamples
in this analysis use synthetic projects.

## The missing second teardown

The V2 review case `frontera_unicos` had four files. The helper defined
two classes and a pair of module fixtures. Two discovery files each
imported one class. The file between them defined its own test.

We use A for `casos` and B for `test_multiple_projects`. The middle file
has the name of a high-cost module to exercise V2's partition rule.

| Discovery file | Method | Defined in |
| --- | --- | --- |
| `test_aaa.py` | `Left.test_left` | A |
| `test_multiple_projects.py` | `T.test_x` | B |
| `test_zzz.py` | `Right.test_right` | A |

Each entry into A incremented its visit counter. Its second `tearDownModule` raised `RuntimeError`. The middle test needed
no fixtures of its own.

| Sequential discovery | A's worker in V2 | B's worker in V2 |
| --- | --- | --- |
| Enter A, run left, leave A | Enter A, run left, run right, leave A | Run middle |
| Run middle | | |
| Enter A, run right, leave A **with error** | | |

Read each column independently. Rows do not imply synchronization.
The [unittest fixture rules](https://docs.python.org/3.12/library/unittest.html#class-and-module-fixtures)
depend on transitions between the defining modules and classes of adjacent
cases. Returning to a module can invoke its fixtures again.

V2 assigned each top-level discovered suite containing a high-cost module
to one worker and the rest to the other. It checked for module ownership
across groups. Here, B's name put it in the high-cost group. Both blocks
from A stayed on the same worker. Filtering out B joined two distinct
visits to A. Unique method IDs, exact multiplicity and correct ownership
all survived that transformation.

The sequential command reported three methods and one additional fixture
error, then exited 1. V2 ran two methods on one worker and one on the
other and exited 0. No method had failed. The error belonged to the
transition after the last method. The same issue can affect class fixtures
when two visits to a class become adjacent.

The [standalone example](examples/fixture_boundary.py) uses English names
and a single linear order for each run. It discovers real files, then
moves the middle block to the end in the grouped variant. This reproduces
the lost boundary without a race, duplicate identifiers, a custom
`load_tests` hook or two live workers. It does not emulate V2's IPC,
supervisor or scheduling.

## V1 had no common inventory

V1 ran discovery in two processes, retaining complementary groups of
top-level suites. Complementary filters only cover everything when applied
to the same input. Importing a test module is executable Python.

In one example a high-cost module claimed a file exclusively on import.
It contained a failing assertion. The following interleaving explains the observed result.

1. The worker selecting ordinary modules imports it first and discards
   the discovered case because it belongs to the high-cost group.
2. The other import fails because the file now exists. The loader
   represents that failure with a synthetic case from `unittest.loader`.
3. The high-cost filter discards that case too. Both workers still have
   passing work. The original assertion and the import error both disappear.

A different scheduling order could expose the failure. A separate controlled
`load_tests` hook selected a different method on its second invocation
via a marker file. The passing method replaced a failing one without
changing the overall count.

There were also gaps outside discovery. An early exit with status zero
could leave work outstanding, even after a failure had been printed.
Some abrupt exits also defeat the reference command. Requiring positive
evidence of completion was an extra guard. Renaming a required launcher
check could leave the other two green. A deliberately widened interval
between child creation and registration let a cancellation leave a worker
alive. Conversely, an empty group or a class skipped before any method
started could turn a legitimate run red.

## V2 verified completion against a changed plan

V2 discovered once, rejected loader errors and forked workers from the
resulting state. A Linux supervisor managed descendants. The coordinator
checked process status and structured completion records against planned
occurrences. This addressed the V1 reproducers. The fixture example shows
the remaining gap between completing a plan and preserving the work that
the plan was meant to describe.

Other tests exposed different assumptions in the design.

- **Import identity.** Importing the launcher's `ci_guard` populated
  `sys.modules`. A later import by a test could bind to that module instead
  of the project's own `ci_guard.py`. In a re-export example a failing
  class disappeared before the inventory was frozen.
- **Omissions.** A fixture could raise `SkipTest` during setup and again
  during registered cleanup. The second valid event could be rejected
  after the first had already accounted for the affected methods.
- **Inherited cleanup.** A single `addModuleCleanup` registration made
  during import was present in both workers after `fork`. Both invoked it.
  Copying a callback does not create a second external resource.
- **Cancellation.** A late signal could be followed by status zero.
  With a full diagnostic pipe the supervisor was still blocked after
  2.3 seconds and exited once the pipe drained. The observation establishes
  a delay, with no bound measured for a permanently blocked reader.

### An interrupt in the real suite

Before the V2 timing series, revision `7c1018d` terminated a worker on
`SIGINT` in `test_partial_technical_failure_timeout_and_interrupt_preserved`.
The test's helper deliberately signals its parent so the code can handle
`KeyboardInterrupt`. Restoring the OS default action killed the worker.
Switching to Python's `signal.default_int_handler` restored the expected
exception and a launcher check covered it. The failed validation stopped
that attempt. A fresh validation and all five pairs used the later revision
listed in the [measurement notes](measurements.md#local-pairs).

### What the regression checks could miss

A mutation exercise changed one behavior at a time in copies of V2 and
ran its checks. The command rejected 9 of 16 targeted changes. Seven
survived and had observable effects in additional examples. One mutant
kept only the last block of each group. A check with just one block per
group could not distinguish it from the original. With an earlier failing
block in the group, the mutant could return zero.

V3's final checks caught all 16 adapted changes plus four more that
initially survived an earlier V3 revision. By then the extra four were
known regression cases. These counts describe the selected mutations,
not an estimate of defect detection in general.

## V3 preserved the boundary but changed the environment

V3 cut the ordered discovery blocks at their midpoint. It chose a single
group before execution if a module crossed the cut, one side was empty
or certain resource registrations were visible. It did not retry failed
parallel runs. It also kept its helper directory out of the import path
and changed the handling of cleanup events and late cancellation. The
five original V2 blocking examples then behaved as required.

Two new examples remained at the final revision.

**Which module did the test import?** V3 tried to remove the import
cache entries introduced by launcher support code. The resulting cache
did not match the one populated by the standard command-line entry point.
On the observed CPython 3.12.3 setup, `from locale import cases` failed
under the reference because the standard library's `locale` was already
loaded. V3 resolved a project helper named `locale.py` and passed. A
`shutil.py` variant kept the same method ID but changed the result of an
assertion about an exported symbol. Python checks the
[module cache](https://docs.python.org/3.12/reference/import.html#the-module-cache)
before searching for a module. The particular names and outcomes depend
on the initial interpreter state.

**Who owned the resource?** A case entered a generator-based context
manager in its constructor, before the fork. It registered the exit
callback only in `setUp`. The planner's preflight inspection therefore
saw no such callback. The reference recorded `create, use, close`.
V3 recorded one creation, one use and **two closes**. Both commands
returned zero. Explicit cleanup in the worker and finalization of a
copy in the planner would explain the trace. The experiment counted
effects without instrumenting garbage collection.

V3 still matched all 1,089 ordinary outcomes in a functional run against
a saved V2 sequential baseline with identical product and test files.
It was the new counterexamples that stopped the investigation. No paired
performance result was established for V3. Its functional run also showed
a large unexplained gap between calendar and monotonic elapsed time.
We draw no speed estimate from it.
