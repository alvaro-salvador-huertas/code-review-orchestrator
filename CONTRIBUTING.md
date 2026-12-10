# Contributing

## Saved-review commands

Run `python3 -m code_review_orchestrator --help` from the checkout. Use `--help` for the argument list or see the [saved-review guide](docs/comparar-revisiones.md) for examples and exit codes.

| Entry point | Implementation |
| --- | --- |
| [`find_review_runs.py`](find_review_runs.py) | [`code_review_orchestrator/saved_reviews/inventory.py`](code_review_orchestrator/saved_reviews/inventory.py) discovers and filters archived reports. |
| [`select_review_runs.py`](select_review_runs.py) | [`code_review_orchestrator/saved_reviews/selection.py`](code_review_orchestrator/saved_reviews/selection.py) saves the ordered pair from an inventory. |
| [`compare_review_runs.py`](compare_review_runs.py) | [`code_review_orchestrator/saved_reviews/comparison.py`](code_review_orchestrator/saved_reviews/comparison.py) reads reports, checks saved pairs and compares findings. |
| [`compare_review_history.py`](compare_review_history.py) | [`code_review_orchestrator/saved_reviews/history.py`](code_review_orchestrator/saved_reviews/history.py) groups findings across consecutive reviews. |

The root scripts forward the CLI and existing Python imports to the same implementation. Code inside `saved_reviews` imports its sibling modules directly. The [demos](examples/compare_review_runs/demo.py) and CLI tests invoke the root scripts, while the [evaluations](evals/compare_review_runs) use the package. The saved-review reader shares bounded file reads with the planning continuation module.

## Planning and preparation

Run [`plan_project.py`](plan_project.py), [`prepare_project.py`](prepare_project.py) and [`plan_pr_review.py`](plan_pr_review.py) as scripts from the checkout. Their internal modules are grouped in `code_review_orchestrator/planning/`.

| Module | Responsibility |
| --- | --- |
| [`plan.py`](code_review_orchestrator/planning/plan.py) | Schema, Git context, reference validation and proposal rendering. |
| [`continuation.py`](code_review_orchestrator/planning/continuation.py) | Bounded reads, archived plans and their provenance, and continuation templates. |
| [`task_config.py`](code_review_orchestrator/planning/task_config.py) | Trusted task configuration and Git helpers. The project flow copies this module and the package initializer into its frozen controller tree. |

## Other root modules

These groups can be reviewed independently in future PRs. Preserve documented commands and check scripts that the controller launches as subprocesses or in containers before moving their implementation.

| Responsibility | Documented commands | Supporting modules and subprocess scripts |
| --- | --- | --- |
| Case and project lifecycle | `run_case.py`, `orchestrate_case.py`, `orchestrate_project.py`, `review_case.py`, `review_project.py`, `repair_case.py`, `repair_project.py` | `case_config.py`, `case_evidence.py`, `project_flow.py`, `project_delivery.py` |
| Run inspection and export | `inspect_run.py`, `inspect_project.py`, `export_runs.py` | |
| Diff review and its evaluation | `review_diff.py`, `evaluate_review_diff.py`, `evaluate_reviewer.py` | `reviewer_configuration.py`, `timeout_diagnostics.py` |
| Isolated Python execution | `python_evaluator.py` | `project_flow_runner.py`, `project_test_inventory.py`, `project_test_runner.py`, `bounded_output.py`, `process_environment.py` |
| Booking exercises | `booking_batch.py`, `booking_http.py`, `check_booking.py` | `booking_core.py` |
