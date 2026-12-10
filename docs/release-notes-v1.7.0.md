# v1.7.0 — Find, compare, and track findings across saved reviews

**English** · [Español](notas-v1.7.0.md)

**Proposed release.** These features are available on `main`. The latest published stable release is [v1.6.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases/tag/v1.6.0).

Two reviews selected the same file. One recorded zero findings. The other flagged a problem. To understand the change, find both reports, decide which one is earlier and save that choice. From the repository root, try the whole workflow with Python 3.12 and local Git. The demo creates synthetic reports and runs offline without credentials, models or Podman.

```bash
python3 -B examples/compare_review_runs/demo.py --seleccion
```

The inventory lists `later` before `older`. The comparison plan assigns `older` to the earlier role. When the demo reopens the plan, the Markdown summary shows a finding about the subtotal on line 1 of `src/informe final.py`.

## Find saved reviews

For a known candidate commit, use `find_review_runs.py --root COLLECTION --candidate SHA` with the full lowercase SHA. To explore the collection, use `--root COLLECTION --inventory`. Combine `--selected-path 'src/informe final.py'` with `--status informe_disponible` to find available reports whose archived file selection contains that exact path. A path mentioned only in a finding's text does not qualify. The diff inventory excludes identifiable snapshots.

Each row is a directory. Copies have separate rows, as do different reviews of the same candidate. Exit code **0** means the query completed for recognizable records, including a search with zero matches. Exit code **1** means the search was partial. Use the verified rows on stdout and inspect `incidencias` for read or traversal problems. `sin_clasificar` counts records whose unknown file selection prevents a path match from being decided after the status filter. Invalid arguments produce **2**. A completed report can have zero findings. An interrupted attempt can retain its candidate SHA while `hallazgos: null` means its finding count is unknown.

## Save and reopen a comparison

Save the inventory with `--format json`. In `select_review_runs.py`, pass that file to `--inventario`, choose two distinct available reports as `--anterior` (earlier) and `--posterior` (later), and give `--guardar` a new plan filename outside both reports. You can choose two verified reports from a partial inventory. The plan retains the search status. The selector exits with **0** after saving, or **2** if the input is invalid or the destination already exists. [Runnable example with a temporary collection](../README.md#save-and-reopen-a-pair)

Reopen the pair with `compare_review_runs.py --seleccion PLAN --repo REPOSITORY`. Alternatively, pass the two directories directly with `--anterior` and `--posterior`. The version 1 plan stores absolute locations. Its content fingerprints cover the bytes of `resultado.json`, `materiales.json`, `revisor/respuesta_original.json` and, when the record documents an invocation, `reserva.json`. A second digest binds the entries to their roles and the inventory state. The instructions and schema fall outside the report fingerprint. You can move the plan. If a report moves, inventory its new location and save a new pair. A changed fingerprint invalidates the selection. Establishing who authored the plan requires separate evidence.

## Interpret and share the result

| JSON group | What the comparison established |
|---|---|
| `en_ambas` | The findings match across the two reports. The result gives the reasons for the match. |
| `solo_posterior` | A later finding has no earlier match within comparable review scope. |
| `no_observados_en_posterior` | The later report did not record the earlier finding within comparable scope. Verify the behavior before concluding that the defect was fixed. |
| `indeterminados` | The available evidence leaves identity or coverage unresolved. Inspect `alcance` for changes in files, sides or criteria. |

Use `--format markdown` to write a summary for a pull request. Read stdout before sharing it. By default the comparator returns **0** when both reports are complete, even if a finding appears only in the later review. An incomplete report or invalid input returns **2**. With `--ci`, **0** means comparable scope with neither unresolved findings nor later-only findings. **1** signals a later-only finding within comparable scope. **2** takes precedence for uncertainty or different scope and prints the comparison. A rejected comparison plan also returns **2**, with a diagnostic on stderr and empty stdout.

## Resolve a match and follow its history

Generate a decision template with `--generar-decisiones` and the two explicit directories. Compare the quoted evidence, record `misma` (same finding) or `distintas` (distinct findings), and explain why. Use `--aplicar-decisiones` with that ordered pair. The effective classification incorporates your decision and the JSON preserves the automatic comparison. Coverage gaps remain visible. Try the worked example:

```bash
python3 -B examples/compare_review_runs/demo.py --decisiones
```

The last step deliberately tries the decision file on a different report. The comparator prints a diagnostic, and the demo succeeds when it rejects that pair.

For three or more reviews, give `compare_review_history.py` the directories in the order you want to study. It follows confirmed matches between adjacent reviews and accepts decisions for individual steps. If the middle review omitted a file, the history keeps the two ends of the gap separate. You can still compare those endpoints directly.

```bash
python3 -B examples/compare_review_runs/demo.py --historial
```

## Compatibility and limits

The new tools read supported version 1 and version 2 diff review records without migration. File selection also accepts more Unicode filenames while preserving the literal path stored by Git. A recognizable partial copy or contradictory commit identities can produce an inventory issue. An isolated `resultado.json` above the 131,072-byte recognition limit can belong to another workflow and is skipped. Keep the relevant Git objects for coverage checks across different commits. [Archive formats and detailed rules (Spanish)](comparar-revisiones.md)

## Related pull requests

[Offline comparison (#65)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/65) underpins [human decisions (#66)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/66), [finding history (#67)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/67) and [Markdown summaries (#68)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/68). [Candidate lookup (#69)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/69), [the filtered inventory (#70)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/70) and [reproducible selection (#71)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/71) let you start from a collection and choose the pair yourself.
