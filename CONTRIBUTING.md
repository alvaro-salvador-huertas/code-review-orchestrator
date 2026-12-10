# Contributing

Run `python3 -m code_review_orchestrator --help` from the checkout. Use the unified CLI in new examples and scripts. Each subcommand delegates to the existing parser and accepts the same arguments as its historical script.

| Subcommand | Historical entry point | Compatibility consumer |
| --- | --- | --- |
| `inventory` | `find_review_runs.py` | v1.7.0 quick starts and the saved-review guide invoke it by path. |
| `select` | `select_review_runs.py` | v1.7.0 examples and scripts create selection files by invoking it by path. |
| `compare` | `compare_review_runs.py` | v1.7.0 examples and saved-review automation use it by path and with `--ci`. |
| `history` | `compare_review_history.py` | The saved-review guide and v1.7.0 notes show direct invocation. |
| `plan` | `plan_project.py` | The planning guide shows direct invocation for new plans, continuations and templates. |
| `prepare` | `prepare_project.py` | The preparation guide and planning walkthroughs show direct invocation from a saved plan. |
| `plan-pr-review` | `plan_pr_review.py` | The diff guide and historical release notes invoke its propose, answer, inspect and preview actions. |

These scripts also expose their existing Python symbols. The entry-point tests cover `python3`, `python3 -m`, `runpy` and loading scripts by file path. Package code and new tests import the implementations directly.

## Package map

| Area | Responsibility |
| --- | --- |
| [`saved_reviews/`](code_review_orchestrator/saved_reviews) | Inventory, selection, comparison and history. The selection and comparison readers share bounded file reads with the planning continuation module. |
| [`planning/`](code_review_orchestrator/planning) | Project and diff planning commands, task preparation, schema, archived plans and trusted task configuration. Older plans keep their recorded source paths and hashes. |
| [`projects/`](code_review_orchestrator/projects) | Project flow, frozen references, evaluation and multi-file delivery validation. |
| [`diff_review/`](code_review_orchestrator/diff_review) | Reviewer configuration and timeout diagnostics, copied at their package paths into new frozen diff evaluations. |

The [saved-review demos](examples/compare_review_runs/demo.py) use the unified CLI. Evaluation fixtures live in [`evals/`](evals/). The project flow copies the package files used by the controller into each new reference. It still stages its standalone evaluator and authority files at the paths expected by subprocesses and saved records.

## Other Python files at the root

| Files | Current consumers |
| --- | --- |
| `run_case.py`, `orchestrate_case.py`, `orchestrate_project.py`, `review_case.py`, `review_project.py`, `repair_case.py`, `repair_project.py` | Documented lifecycle commands. Several also run from frozen controllers or provide the runtime used by those copies. |
| `inspect_run.py`, `inspect_project.py`, `export_runs.py` | Documented inspection and export commands. Some are also task editables or evaluators' CLI targets. |
| `review_diff.py`, `evaluate_review_diff.py`, `evaluate_reviewer.py` | Documented review and evaluation commands. The diff reviewer emits preview commands referring to its script path, and evaluation archives hold executable copies. |
| `reviewer_configuration.py` | Compatibility import used by the unchanged diff reviewer. Its implementation and the adapter are both copied into frozen diff evaluations. |
| `python_evaluator.py` | Evaluator entry point used by setup instructions and CI. |
| `project_flow_runner.py`, `project_test_inventory.py`, `project_test_runner.py` | Standalone subprocess runners and inventory utility. Evaluation guides also show direct invocation. Frozen references, container mounts and provenance checks use their basenames. |
| `bounded_output.py`, `case_config.py`, `case_evidence.py`, `process_environment.py` | Runtime support copied alongside standalone controllers or passed to the isolation runtime. The environment and evidence files also appear in historical source manifests. |
| `booking_batch.py`, `booking_core.py`, `booking_http.py`, `check_booking.py` | Example task editables and commands. Task configurations, prompts and acceptance scripts refer to these root paths. |

Before removing the seven historical entry points, migrate unpinned guide examples and scripts that still use their paths or import names. Keep the v1.7.0 instructions with their tagged checkout. Update the compatibility tests once support for those paths is retired.
