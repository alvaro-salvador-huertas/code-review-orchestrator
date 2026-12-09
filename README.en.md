# Code Review Orchestrator

[Leer en español](README.md)

Code Review Orchestrator helps a human maintainer decide whether to accept a change proposed by an agent. For scoped Python tasks, a developer works on a copy, an independent evaluator runs the prepared tests, and a reviewer examines the candidate against the contract and evidence. The controller limits attempts and records decisions, including failures. The maintainer decides whether to merge the change.

**The latest stable release is v1.6.0.** It can compare local branches from their common ancestor and shows which eligible files a review proposal leaves out. On `main`, you can also find saved diff reviews, choose two reports and repeat the comparison offline. That workflow is the proposed v1.7.0 release. [v1.6.0 release](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases/tag/v1.6.0) · [v1.6.0 notes (Spanish)](docs/notas-v1.6.0.md) · [Proposed v1.7.0 notes (Spanish)](docs/notas-v1.7.0.md)

## Compare two saved reviews in five minutes

From the root of a clone of `main`, run the demo with Python 3.12 and Git. It creates a temporary repository and two synthetic reports. It works offline, without credentials, model calls, Podman or execution of the candidate.

```bash
python3 -B examples/compare_review_runs/demo.py --seleccion
```

Look at the order. The inventory lists `later` first because it sorts by directory. Both reports selected `src/informe final.py`. The demo chooses `older` as `anterior` (earlier, zero findings) and `later` as `posterior` (later, one finding), then prints their fingerprints. It reopens the saved pair and renders Markdown. Under `Hallazgos nuevos` you can read the later reviewer's observation that the subtotal always starts at zero.

Compare the findings within the scope of each report. A finding that disappears needs a separate check before you can call it fixed. Human decisions apply to the ordered pair they were made for. A history links confirmed matches across adjacent reviews and leaves gaps visible when a file went unreviewed.

### Use the workflow with your reports

1. **Find the reports.** Use `find_review_runs.py` with `--root` and `--inventory`. Combine `--selected-path` with `--status informe_disponible` to find available reports whose archived selection contains that exact path. For a known candidate, use `--root COLLECTION --candidate SHA` with the full lowercase SHA (40 or 64 hexadecimal digits). The path and status filters belong to inventory mode. Each location has its own row, including copies. Reviews of the same candidate commit may cover different files or use different criteria.
2. **Choose the roles.** Save the JSON that `--inventory --format json` writes to stdout. Pass that file to `select_review_runs.py --inventario` and choose two distinct directories from `registros[].directorio`. Specify `--anterior` and `--posterior` explicitly. Even a partial inventory can provide a pair if both selected reports are verified and available. `--guardar` writes a new plan with absolute locations and the inventory's completeness state.
3. **Repeat the comparison.** Open the plan with `compare_review_runs.py --seleccion`. It rechecks the two reports. Supply the local commit objects with `--repo` when comparing different commits. Text, JSON and Markdown use the same classification. The guide also covers explaining uncertain matches with human decisions and following findings across three or more reviews. [Commands you can run with the demo files (Spanish)](docs/comparar-revisiones.md)

A count of zero means that the available report recorded no findings across its selected files. An interrupted attempt has an unknown finding count (`hallazgos: null`). If its selection is also unknown (`archivos: null`), a path query may still have a potential match. `sin_clasificar` counts those unresolved path matches after the status filter. `incidencias` identifies directories or records the search could not read or interpret. Completeness applies to recognizable diff records. For example, an isolated `resultado.json` over 131,072 bytes can belong to another workflow and is skipped.

| Command | Exit codes |
| --- | --- |
| Search or inventory | **0** complete, including zero matches. **1** partial, with verified rows on stdout and diagnostics on stderr. **2** invalid input. |
| Save the pair | **0** saved. **2** rejected, for example if a report disagrees with its inventory row or the destination already exists. |
| Compare the pair | **0** both reports complete (default mode). **2** incomplete report or invalid input. With `--ci`, **1** means a finding appears only in the later report with comparable scope. Uncertainty or different scope takes precedence and returns **2**. |

When the pair is saved, each report gets a SHA-256 fingerprint derived from the exact bytes of `resultado.json`, `materiales.json` and `revisor/respuesta_original.json`, plus `reserva.json` when the record documents an invocation. Instructions, schema and logs fall outside that fingerprint. A second digest binds the entries, their locations and roles, and the inventory state. These checks detect changes since selection. Older inventory rows only establish the metadata they contain. Authorship requires separate evidence. You can move the plan. If a report moves, inventory its new location and save a new pair. A failed identity check returns **2** with empty stdout and a diagnostic on stderr. A valid `--ci` comparison with uncertainty still prints its report.

## Inspect a run or perform a new review

To see how a controller decision is recorded, read the synthetic approved run bundled with the project. This command uses only the Python standard library. The final line reports the inspector's own result, `Consulta: completada (código 0)`. The test counts describe the fixture. [Inspector fixture guide (Spanish)](examples/inspect_run/README.md)

```bash
python3 -B inspect_run.py --run examples/inspect_run/aprobada
```

- **Static review.** Preview changes to one to three Python, Java or C++ files using local Git. The initial GitHub PR preview also needs a full clone, network access and `gh` with read access. Sending materials to a model requires authenticated Codex access, explicit `--invoke-model` and a new `--output` directory. [Static review guide (Spanish)](docs/revision-diff.md)
- **Python evaluation.** The supported project evaluation paths run candidate tests in rootless Podman on Linux with delegated cgroups v2 and a separately prepared, pinned image. These isolation guarantees apply to the documented evaluator paths. [Isolation and limits (Spanish)](docs/aislamiento-evaluador-python.md)
- **Planning and evidence.** The planner produces a draft for human review. Private run records stay outside Git in `runs/`. Published case reports distinguish actual agent runs from synthetic demonstrations. [Project planning (Spanish)](docs/planificacion-proyectos.md) · [Recorded results (Spanish)](docs/cierre-v1.md) · [Credentials and environments (Spanish)](docs/credenciales-y-entornos.md)
