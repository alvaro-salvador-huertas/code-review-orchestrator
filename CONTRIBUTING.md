# Contributing

## Saved-review commands

Run the entry points below with `python3` from the checkout. Use `--help` for the argument list or see the [saved-review guide](docs/comparar-revisiones.md) for examples and exit codes.

| Entry point | Implementation |
| --- | --- |
| [`find_review_runs.py`](find_review_runs.py) | [`saved_reviews/inventory.py`](saved_reviews/inventory.py) discovers and filters archived reports. |
| [`select_review_runs.py`](select_review_runs.py) | [`saved_reviews/selection.py`](saved_reviews/selection.py) saves the ordered pair from an inventory. |
| [`compare_review_runs.py`](compare_review_runs.py) | [`saved_reviews/comparison.py`](saved_reviews/comparison.py) reads reports, checks saved pairs and compares findings. |
| [`compare_review_history.py`](compare_review_history.py) | [`saved_reviews/history.py`](saved_reviews/history.py) groups findings across consecutive reviews. |

The root scripts forward the CLI and existing Python imports to the same implementation. Code inside `saved_reviews` imports its sibling modules directly. The [demos](examples/compare_review_runs/demo.py) and CLI tests invoke the root scripts, while the [evaluations](evals/compare_review_runs) use the package. `review_diff.py`, `case_evidence.py` and `project_plan_continuation.py` are shared with other workflows, so they still live at the root.

## Other root modules

These groups can be reviewed independently in future PRs. Preserve documented commands and check scripts that the controller launches as subprocesses or in containers before moving their implementation.

| Responsibility | Documented commands | Supporting modules and subprocess scripts |
| --- | --- | --- |
| Planning and preparation | `plan_project.py`, `prepare_project.py`, `plan_pr_review.py` | `project_plan.py`, `project_plan_continuation.py`, `project_task_config.py` |
| Case and project lifecycle | `run_case.py`, `orchestrate_case.py`, `orchestrate_project.py`, `review_case.py`, `review_project.py`, `repair_case.py`, `repair_project.py` | `case_config.py`, `case_evidence.py`, `project_flow.py`, `project_delivery.py` |
| Run inspection and export | `inspect_run.py`, `inspect_project.py`, `export_runs.py` | |
| Diff review and its evaluation | `review_diff.py`, `evaluate_review_diff.py`, `evaluate_reviewer.py` | `reviewer_configuration.py`, `timeout_diagnostics.py` |
| Isolated Python execution | `python_evaluator.py` | `project_flow_runner.py`, `project_test_inventory.py`, `project_test_runner.py`, `bounded_output.py`, `process_environment.py` |
| Booking exercises | `booking_batch.py`, `booking_http.py`, `check_booking.py` | `booking_core.py` |
