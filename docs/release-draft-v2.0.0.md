# v2.0.0 — Migrate root scripts to the unified CLI

**Breaking change for v1.7.0 users.** This release removes eleven root Python scripts and their top-level import names. Run automation from the controller checkout using `python3 -m code_review_orchestrator SUBCOMMAND` followed by the original arguments. In Python, import the corresponding package module. [Script, subcommand and import migration table](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/8940b357b2564f69873c83e52dfb69180877ecba/CONTRIBUTING.md#migrating-root-scripts)

For example, replace `python3 inspect_run.py --run examples/inspect_run/aprobada` with `python3 -m code_review_orchestrator inspect-run --run examples/inspect_run/aprobada`. Replace `from inspect_run import read_inspection` with `from code_review_orchestrator.inspection.run import read_inspection`.

An archived preview reproduced its saved review using its own controller, dependencies and Git repository. New campaigns run the CLI from their frozen source directory. The inspector and CSV evaluators also passed against standalone candidates that supplied their historical scripts. [Code changes from v1.7.0 through the merge of PR #77](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/compare/v1.7.0...8940b357b2564f69873c83e52dfb69180877ecba)

The push to main at `8940b357` passed 1,042 ordinary tests and skipped 13 optional integrations. All 13 rootless Podman integrations passed on PR #77 on the same Git tree, `56a55d58`. [Main CI](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48770577427) · [Podman job](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48766920647/job/149920878655)
