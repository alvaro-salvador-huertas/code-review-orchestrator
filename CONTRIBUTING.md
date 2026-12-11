# Contributing

Run `python3 -m code_review_orchestrator --help` from the checkout. Use the unified CLI in new examples and scripts. Each subcommand delegates to the existing parser and accepts the same arguments as its historical script.

| Subcommand | Historical entry point | Compatibility consumer |
| --- | --- | --- |
| `inventory` | `find_review_runs.py` | v1.7.0 quick starts and existing inventory callers invoke it by path. |
| `select` | `select_review_runs.py` | v1.7.0 examples and scripts create selection files by invoking it by path. |
| `compare` | `compare_review_runs.py` | v1.7.0 examples and saved-review automation use it by path and with `--ci`. |
| `history` | `compare_review_history.py` | The v1.7.0 notes show direct invocation. |
| `plan` | `plan_project.py` | Older walkthroughs and scripts invoke it for plans, continuations and templates. Its name appears in archived provenance. |
| `prepare` | `prepare_project.py` | Older walkthroughs and scripts invoke it to prepare a draft from a saved plan. |
| `plan-pr-review` | `plan_pr_review.py` | Historical release notes invoke its propose, answer, inspect and preview actions. |
| `review-diff` | `review_diff.py` | Existing preview commands and earlier evaluation copies use the script path. New campaigns invoke the module from the frozen source tree. |
| `inspect-run` | `inspect_run.py` | The inspect-json task evaluates this specific candidate path. Checkout acceptance and contrasts use `--unified-cli`. |
| `inspect-project` | `inspect_project.py` | Existing inspection scripts and historical docs use the file path. |
| `export-runs` | `export_runs.py` | The export-csv task evaluates this specific candidate path. Acceptance of the checkout uses `--unified-cli`. |

These scripts also expose their existing Python symbols. The entry-point tests cover `python3`, `python3 -m`, `runpy` and loading scripts by file path. Package code and new tests import the implementations directly.

## Package map

| Area | Responsibility |
| --- | --- |
| [`saved_reviews/`](code_review_orchestrator/saved_reviews) | Inventory, selection, comparison and history. The selection and comparison readers share bounded file reads with the planning continuation module. |
| [`planning/`](code_review_orchestrator/planning) | Project and diff planning commands, task preparation, schema, archived plans and trusted task configuration. Older plans keep their recorded source paths and hashes. |
| [`projects/`](code_review_orchestrator/projects) | Project flow, frozen references, evaluation and multi-file delivery validation. |
| [`diff_review/`](code_review_orchestrator/diff_review) | Static diff review, reviewer configuration and timeout diagnostics, copied at their package paths into new frozen diff evaluations. |
| [`inspection/`](code_review_orchestrator/inspection) | Readers for general and project orchestration records. |
| [`exporting/`](code_review_orchestrator/exporting) | CSV export from v1 inspector JSON. |

The [saved-review demos](examples/compare_review_runs/demo.py) and active guides use the unified CLI. Run commands generated through it from the controller checkout. Previously generated commands may name the frozen or historical script directly. Saved previews can be reopened through either entry point.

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

Before removing historical entry points, migrate any remaining callers and freeze manifests that refer to them. Moving candidate paths requires updating the task and evaluator contracts together. Keep the v1.7.0 instructions with their tagged checkout and retain the recorded paths in old evidence.
