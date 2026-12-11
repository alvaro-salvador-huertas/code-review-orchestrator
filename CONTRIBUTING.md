# Contributing

Run `python3 -m code_review_orchestrator --help` from the checkout. Use the unified CLI in new examples and scripts. Each subcommand delegates to the existing parser and accepts the same arguments as its historical script.

## Migrating root scripts

Run terminal automation from the controller checkout with `python3 -m code_review_orchestrator SUBCOMMAND` followed by the original arguments. For Python callers, import the module in the last column under `code_review_orchestrator` (for example, `from code_review_orchestrator.saved_reviews import comparison`).

| Removed file | Subcommand | Python module under `code_review_orchestrator` |
| --- | --- | --- |
| `find_review_runs.py` | `inventory` | `saved_reviews.inventory` |
| `select_review_runs.py` | `select` | `saved_reviews.selection` |
| `compare_review_runs.py` | `compare` | `saved_reviews.comparison` |
| `compare_review_history.py` | `history` | `saved_reviews.history` |
| `plan_project.py` | `plan` | `planning.plan_project` |
| `prepare_project.py` | `prepare` | `planning.prepare_project` |
| `plan_pr_review.py` | `plan-pr-review` | `planning.plan_pr_review` |
| `review_diff.py` | `review-diff` | `diff_review.review_diff` |
| `inspect_run.py` | `inspect-run` | `inspection.run` |
| `inspect_project.py` | `inspect-project` | `inspection.project` |
| `export_runs.py` | `export-runs` | `exporting.csv_runs` |

This checkout removes the eleven file paths and their top-level Python module names. Direct execution, `python3 -m OLD_NAME`, top-level imports, `runpy` and `importlib` loaders that name those files or modules all require migration. Tests for wrapper exports, import order and loading by file path applied to checkouts that shipped the wrappers. The command regressions exercise the package CLI.

## Package map

| Area | Responsibility |
| --- | --- |
| [`saved_reviews/`](code_review_orchestrator/saved_reviews) | Inventory, selection, comparison and history. The selection and comparison readers share bounded file reads with the planning continuation module. |
| [`planning/`](code_review_orchestrator/planning) | Project and diff planning commands, task preparation, schema, archived plans and trusted task configuration. Older plans keep their recorded source paths and hashes. |
| [`projects/`](code_review_orchestrator/projects) | Project flow, frozen references, evaluation and multi-file delivery validation. |
| [`diff_review/`](code_review_orchestrator/diff_review) | Static diff review, reviewer configuration and timeout diagnostics, copied at their package paths into new frozen diff evaluations. |
| [`inspection/`](code_review_orchestrator/inspection) | Readers for general and project orchestration records. |
| [`exporting/`](code_review_orchestrator/exporting) | CSV export from v1 inspector JSON. |

The [saved-review demos](examples/compare_review_runs/demo.py) and active guides use the unified CLI. Run commands generated through it from the controller checkout. Previously generated commands may name the frozen or historical script directly. Run archived commands with the controller copy that produced them. Use `review-diff --from-preview` with the recorded repository to read a saved view from this checkout.

Evaluation fixtures live in [`evals/`](evals/). With `--unified-cli`, the inspect-json contrasts stage the reader and dispatcher in a portable copy and invoke the module from that directory. The project flow passes only `--project` to its evaluators. That keeps the original candidate-file contract for inspect-json and export-csv.

## Other Python files at the root

| Files | Current consumers |
| --- | --- |
| `run_case.py`, `orchestrate_case.py`, `orchestrate_project.py`, `review_case.py`, `review_project.py`, `repair_case.py`, `repair_project.py` | Documented lifecycle commands. Several also run from frozen controllers or provide the runtime used by those copies. |
| `evaluate_review_diff.py`, `evaluate_reviewer.py` | Evaluation entry points with executable copies in their frozen archives. |
| `reviewer_configuration.py` | Historical import path for reviewer settings, also present in earlier frozen diff evaluations. |
| `python_evaluator.py` | Evaluator entry point used by setup instructions and CI. |
| `project_flow_runner.py`, `project_test_inventory.py`, `project_test_runner.py` | Standalone subprocess runners and inventory utility. Evaluation guides also show direct invocation. Frozen references, container mounts and provenance checks use their basenames. |
| `bounded_output.py`, `case_config.py`, `case_evidence.py`, `process_environment.py` | Runtime support copied alongside standalone controllers or passed to the isolation runtime. The environment and evidence files also appear in historical source manifests. |
| `booking_batch.py`, `booking_core.py`, `booking_http.py`, `check_booking.py` | Example task editables and commands. Task configurations, prompts and acceptance scripts refer to these root paths. |

Keep candidate paths in task contracts, tagged commands in the v1.7.0 instructions, and recorded paths and hashes in archived evidence.
