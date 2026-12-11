# v2.0.0 — Migrate root scripts to the unified CLI

**English** · [Español](notas-v2.0.0.md)

**Breaking change.** The v2.0.0 candidate removes eleven Python scripts from the repository root and their top-level import names. If a scheduled job calls `inspect_run.py`, or a Python program imports `inspect_run`, update the caller before switching checkouts. The latest published stable release is [v1.7.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases/tag/v1.7.0).

## Migrate an automation

From the root of the **v1.7.0 tag**, read the bundled synthetic run as JSON.

```bash
python3 -B inspect_run.py --run examples/inspect_run/aprobada --format json
```

From the root of the **v2.0.0 candidate**, run the same query.

```bash
python3 -B -m code_review_orchestrator inspect-run --run examples/inspect_run/aprobada --format json
```

Both commands exit with code 0. In the JSON, `consulta.estado` is `completada` and `ejecucion.estado` is `aprobada`. In a shell script or scheduled job, set the working directory to the candidate checkout and pass the original arguments after the subcommand. For Python callers, replace `from inspect_run import read_inspection` with `from code_review_orchestrator.inspection.run import read_inspection`. Invocations using `python3 -m OLD_NAME`, `runpy` or `importlib` to load a removed name or file also need updating. [All eleven terminal and Python replacements](../CONTRIBUTING.md#migrating-root-scripts)

Six supporting modules also moved between v1.7.0 and this candidate. Code that imported planning, delivery, project flow or timeout helpers directly can find their implementations under `planning/`, `projects/` and `diff_review/` in the package. [Package map](../CONTRIBUTING.md#package-map)

To try the saved-review workflow in the candidate checkout, run the offline demo with Python 3.12 and Git.

```bash
python3 -B examples/compare_review_runs/demo.py --seleccion
```

The demo inventories two synthetic reports, saves their order, and reopens the pair. Look for the finding on line 1 of `src/informe final.py` in the Markdown summary.

## Replay a frozen review

For a saved PR preview, start in the archived controller directory that contains its original `review_diff.py` and dependencies. Set `REVIEW_REPO` to the absolute path of the Git repository containing the recorded commits and `SAVED_PREVIEW` to the absolute path of the saved JSON. This reopens the view locally.

```bash
python3 -B -E -s review_diff.py --repo "$REVIEW_REPO" --from-preview "$SAVED_PREVIEW"
```

Keep the original command, source files and fingerprints together. In the verified historical copy, the controller loaded its own dependencies and reproduced the saved review. A new synthetic campaign used its packaged controller in `preparacion/fuentes/` and Git objects in `preparacion/repo.git` for all eight cases. [Frozen diff evaluation](evaluacion-review-diff.md)

## Evaluate a standalone candidate

For the inspector and CSV task contracts, pass `--project` to the protected evaluator with the path to the candidate. It runs that candidate’s own `inspect_run.py` or `export_runs.py`. To evaluate the packaged CLI in a checkout, pass `--unified-cli --project` with that checkout’s path. The standalone candidates passed 14 inspector and 17 CSV acceptance tests in rootless Podman. [Inspector acceptance](../evals/tareas_reales/inspect_json/README.md) · [CSV acceptance](../evals/tareas_reales/export_csv/README.md)

## Verification

The push to `main` at `8940b35` passed 1,042 ordinary tests and skipped 13 opt-in integrations. The separate rootless Podman job on PR #77 passed all 13 integrations on the same Git tree, `56a55d58`. The workflow runs that job on pull requests. [Ordinary tests on main](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48770577427/job/149933358393) · [Rootless integrations on PR #77](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48766920647/job/149920878655)
