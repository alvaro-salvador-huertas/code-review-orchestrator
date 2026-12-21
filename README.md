# Code Review Orchestrator

**English** · [Español](README.es.md)

Code Review Orchestrator helps maintainers decide whether to accept a change proposed by an agent. You can run independent tests on a Python task, review a diff without running the code, or compare findings from saved reviews offline. You set the scope and decide what to merge.

<a id="inicio-rápido-sin-credenciales"></a>

## Quick start

Run these examples from the root of this checkout with **Python 3.12**. They work without installing the package, providing credentials, calling models or running Podman. The CLI reports results in Spanish.

| Goal | Start here | Additional requirements |
|---|---|---|
| Check a change before sharing code | [Inspect exclusions and read the full preview](docs/release-notes-v2.1.0.md#try-it-locally) | Git with the relevant commits, Bash and `mktemp` for the example |
| Read a saved run | [Distinguish a successful query from a failed run](#unified-command-line) | A source archive is enough |
| Compare two reviews | [Try the selection demo](#compare-two-reviews) | Git, even without project history |

**Using v2.0.0?** Follow the [guide for that tag](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/v2.0.0/docs/revision-diff.md). In the listing below, replace `--explain-exclusions` with `--reviewable-only`. Reopen saved previews without `--format` for JSON. Exclusion details and text previews came later. [Published releases](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases)

### Inspect a local change

If you need a copy, use Git to download the public history. This step requires network access and creates a new directory. Continue with the README in that checkout.

```bash
git clone https://github.com/alvaro-salvador-huertas/code-review-orchestrator.git
cd code-review-orchestrator
```

In a clone containing both commits from PR #25, inspect the scope offline. File names can be private.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . \
  --base 8e6415f117d1056f560801574297890d5ead9e17 \
  --candidate 9318c5b02c20daa7362194f40a2e4c2ee36ce38d \
  --list-files --explain-exclusions
```

Look for `booking_batch.py` under `elegibles_por_metadatos` (`archivos` in the filtered v2.0.0 listing). It passes the [metadata filter](docs/revision-diff.md#entender-qué-rutas-quedan-fuera).

**With the new options in this checkout**, [save the preview](docs/release-notes-v2.1.0.md#try-it-locally) with `--save-preview`. [Reopen the saved JSON](docs/revision-diff.md#leer-los-materiales-antes-de-autorizar-una-revisión) with `--from-preview VIEW --format text` before sharing anything. Check the complete file versions as well as the patch. [When to stop](docs/release-notes-v2.1.0.md#when-to-stop) shows how even a selection of every eligible path can miss essential evidence.

### Compare two reviews

The [selection demo](examples/compare_review_runs/demo.py) creates a temporary Git repository and two synthetic reviews. It works from a source archive without `.git`.

```bash
python3 -B examples/compare_review_runs/demo.py --seleccion
```

The inventory sorts by directory name and lists `later` before `older`. The demo chooses `older` as `anterior` (earlier) and `later` as `posterior` (later). It reopens the plan, verifies the saved fingerprints and prints a Markdown summary. Look for this excerpt.

```text
## Hallazgos nuevos

- `src/informe final.py`:1 (candidato) · `El subtotal siempre empieza en cero.`
```

Both reviews covered the same file. The earlier one recorded zero findings. Only the later one flagged the subtotal on line 1 of the candidate. This is a simulated observation. The demo never tests the calculation.

<a id="demo-sin-modelo"></a>

## Unified command line

Run `python3 -B -m code_review_orchestrator --help` to list commands. For example, `inspect-run` reads a [bundled synthetic record](examples/inspect_run/README.md) using only the Python standard library.

```bash
python3 -B -m code_review_orchestrator inspect-run --run examples/inspect_run/aprobada --format json
```

Expect exit code **0**. In the JSON, `consulta.estado` is `completada` because the inspector finished reading the record. `ejecucion.estado` is `aprobada` because that was the recorded outcome.

```bash
python3 -B -m code_review_orchestrator inspect-run --run examples/inspect_run/fallo_agente --format json
```

The inspector also exits with **0** here. It successfully read a failed run. The record reports `fallo_agente` and `ejecucion.codigo_salida` is **3**.

<a id="guarda-tu-propia-pareja"></a>

## Save and reopen a pair

Run this block in one Bash session from the root of this checkout. It uses `mktemp` to create a fresh workspace. The demo writes its output to `$work/demo.log` and creates `inventario.json` and `pareja.json` under `$demo`. You will create a separate inventory and plan. Stop if a command fails.

```bash
work=$(mktemp -d) &&
demo="$work/revisión local" &&
python3 -B examples/compare_review_runs/demo.py --seleccion --output "$demo" > "$work/demo.log" &&
python3 -B -m code_review_orchestrator inventory \
  --root "$demo/revisiones guardadas" \
  --inventory --selected-path 'src/informe final.py' \
  --status informe_disponible --format json > "$demo/inventory.json" &&
python3 -B -m code_review_orchestrator select \
  --inventario "$demo/inventory.json" \
  --anterior 'revisiones guardadas/older' \
  --posterior 'revisiones guardadas/later' \
  --guardar "$work/pair.json" &&
python3 -B -m code_review_orchestrator compare \
  --seleccion "$work/pair.json" --repo "$demo/repo.git" --format markdown
```

The last command reads `$work/pair.json`. Its Markdown should show the same subtotal finding. The two relative report paths passed to `select` start at the directory containing `inventory.json`.

**Search by commit.** In the same shell, look up the later candidate by its full lowercase SHA. Expect one record for `later`.

```bash
python3 -B -m code_review_orchestrator inventory \
  --root "$demo/revisiones guardadas" \
  --candidate 38e7e6046d89335c2f1cc3b12770725b6ef1c21e --format json
```

Use `--candidate` **instead of** `--inventory`. Only `--inventory` accepts filters for an exact path in the archived selection (`--selected-path`) and report status (`--status`). Use `--inventory --format json` to produce the input for `select`.

**Use your own reports.** Point `--root` at the collection and redirect the inventory to a new file. Each row represents a location, including copies. Reviews of the same candidate can cover different files. Choose two distinct `registros[].directorio` values with `estado` set to `informe_disponible`. Give `--guardar` an unused filename in an existing directory outside both reports. If the file exists, `select` exits with **2** and preserves it. Discovery and selection need only Python and the records.

### Reopen a v1.7.0 plan

Already have a plan? From the root of this checkout, set `plan` to the path of your saved JSON plan and `repo` to the repository containing the reviewed commits. Keep those Git objects for coverage checks across commits. To practice with the new pair instead, set `plan="$work/pair.json"` and `repo="$demo/repo.git"` in the same Bash session.

```bash
python3 -B -m code_review_orchestrator compare \
  --seleccion "$plan" --repo "$repo" --format markdown
```

We reopened the plan from the v1.7.0 selection demo in v2.0.0 with the original reports in place. You can move the plan because it stores absolute report paths. It also records the roles and SHA-256 fingerprints of the artifacts read at selection time.

If a report moves, [rebuild the inventory and select again](docs/comparar-revisiones.md#guardar-una-pareja-del-inventario-y-repetir-la-comparación). A missing location or a fingerprint mismatch produces exit code **2**, a diagnostic on stderr and empty stdout. Fingerprints detect changes since selection. Authorship requires separate evidence.

<a id="uso-desde-la-raíz-del-proyecto"></a>
<a id="cómo-funciona"></a>
<a id="roles-y-decisiones"></a>
<a id="planificación-y-llamadas-a-modelos"></a>
<a id="preparar-una-tarea-desde-un-plan-sin-modelo"></a>

## Choose a workflow

The detailed guides in this section are in Spanish.

- **Plan a task.** Running `plan` with a new request can call Codex. Review the proposed scope, questions and acceptance criteria. You can [prepare a task](docs/preparacion-tareas.md) locally from a [saved plan](docs/planificacion-proyectos.md).
- **Evaluate Python changes.** You define the [task and tests](docs/tareas-configurables.md). A developer agent works on a copy, an independent evaluator runs the tests and a reviewer examines the change and recorded results. The [controller](docs/orquestacion-proyectos.md) limits attempts and preserves the evidence. [Workflow and budgets](docs/funcionamiento.md)
- **Review a diff.** Choose two commits, one to three Python, Java or C++ files and explicit criteria. Inspect the preview before authorizing a reviewer to read the source and patch. [Static review](docs/revision-diff.md) archives the findings and locations without executing the candidate.
- **Trace a finding.** [Compare saved reports](docs/comparar-revisiones.md) directly or via a plan. You can [resolve uncertain matches with a written rationale](docs/comparar-revisiones.md#resolver-parejas-indeterminadas) for an ordered pair. [History](docs/comparar-revisiones.md#seguir-un-historial-de-tres-o-más-revisiones) links confirmed matches between adjacent reviews and leaves gaps where coverage is missing.

<a id="preparar-el-evaluador-aislado"></a>
<a id="revisar-una-pr-de-github"></a>
<a id="revisar-un-diff-local-sin-modelo"></a>

## Requirements by workflow

- **Isolated Python tests** require Linux, rootless Podman, subordinate UID/GID ranges, delegated cgroups v2 and an image pinned by digest. Prepare the image first. The evaluator checks the controls before running tests without network access. Isolation covers the [documented evaluator paths](docs/aislamiento-evaluador-python.md).
- **Local diff previews** use Git. Fetching PR metadata also requires network access and `gh` with read access. Model calls require an authenticated Codex CLI and access to the service. For a static review, `--invoke-model` authorizes the call and `--output` names a new directory. [Credentials and environments](docs/credenciales-y-entornos.md)

<a id="evidencia-y-límites"></a>
<a id="intervención-humana-y-límites"></a>
<a id="resultados-reales-y-simulados"></a>
<a id="ampliación-a-ambos-casos-15-de-octubre-de-2026"></a>

## Evidence and limits

- **Discovery.** Exit code **0** means the query completed for recognizable records, even with no matches. **1** means partial results. Check `incidencias` and, for inventories, `sin_clasificar`. You can select two verified, available reports from a partial inventory. The plan retains that status.
- **Interpretation.** Zero findings is a known count. An interrupted attempt has an unknown count (`hallazgos: null`). Without the archived materials, the file selection is also unknown (`archivos: null`). If a finding disappears, verify the behavior before concluding that the defect was fixed.
- **Comparison.** The demo’s final `compare` command returns **0** by default. With [`--ci`](docs/comparar-revisiones.md#usar-el-resultado-en-ci), a later-only finding in comparable scope returns **1**. Uncertainty or a scope difference takes precedence and returns **2** with the comparison on stdout.

[Review scope evaluation](evals/review_scope/README.md) replays synthetic predictions offline. It does not choose files for the CLI. The [test suite study](docs/engineering/test-suite-performance/README.md) explains why differences in test outcomes outweighed local speedups and the suite still runs sequentially.

For the v2.0.0 source tree, see the [ordinary tests on the push to main](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48995400849/job/150699269712) and the [rootless Podman integrations on PR #79](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48993985300/job/150694747916). The PR job ran on a synthetic merge with the same tree.

<a id="versiones-y-documentación"></a>

## Documentation and releases

[Scope and previews in v2.1.0](docs/release-notes-v2.1.0.md) · [Migration to v2.0.0](docs/release-notes-v2.0.0.md)

**Upgrading from v1.7.0?** v2.0.0 removes eleven scripts from the repository root. Their top-level Python module names are gone too. Use the [command and import table](CONTRIBUTING.md#migrating-root-scripts) to update callers. If you already have a comparison plan, [reopen the saved pair](#reopen-a-v170-plan).

[Project summaries and CSV export](docs/inspector-proyectos.md) · [Earlier case studies](docs/historial.md#experimento-multicaso-del-15-de-octubre) · [Product walkthroughs](docs/cierre-v1.md#recorridos-de-producto) · [Published releases](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases)

Historical notes reflect the release status and commands at the time. [v1.7.0](docs/release-notes-v1.7.0.md) introduced the selection demo. Earlier notes in Spanish cover [v1.6.0](docs/notas-v1.6.0.md), [v1.5.0](docs/notas-v1.5.0.md), [v1.4.0](docs/notas-v1.4.0.md), [v1.3.0](docs/notas-v1.3.0.md) and [v1.2.0](docs/notas-v1.2.0.md).

## License

This project is licensed under the [MIT License](LICENSE).
