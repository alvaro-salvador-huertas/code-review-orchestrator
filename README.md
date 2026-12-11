# Code Review Orchestrator

**English** · [Español](README.es.md)

Code Review Orchestrator helps maintainers decide whether to accept a code change proposed by an agent. It runs independent tests for scoped Python tasks, supports static code review against explicit criteria, and preserves the evidence behind each decision. If you already have saved reviews, you can compare their findings offline and save the exact pair for later. A person chooses the scope and decides whether to merge.

The latest stable release is [v1.7.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases/tag/v1.7.0). See the [published release notes](docs/release-notes-v1.7.0.md).

<a id="inicio-rápido-sin-credenciales"></a>

For the v2.0.0 candidate, see the [migration notes](docs/release-notes-v2.0.0.md) and the [script, subcommand and Python import table](CONTRIBUTING.md#migrating-root-scripts).

## Quick start

Clone the public repository at the v1.7.0 tag. This step uses the network.

```bash
git clone --branch v1.7.0 https://github.com/alvaro-salvador-huertas/code-review-orchestrator.git
cd code-review-orchestrator
```

From the repository root, run the [selection demo](examples/compare_review_runs/demo.py) with Python 3.12 and Git. It creates a temporary Git repository and two synthetic reviews. The demo runs offline without credentials, model calls or Podman.

> **Version note:** This demo is available starting with [v1.7.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases/tag/v1.7.0).

```bash
python3 -B examples/compare_review_runs/demo.py --seleccion
```

The inventory lists `later` first because it sorts by directory. The demo explicitly chooses `older` as `anterior` (earlier review) and `later` as `posterior` (later review). It saves the pair, reopens it, checks both reports and prints this Markdown:

```text
## Hallazgos nuevos

- `src/informe final.py`:1 (candidato) · `El subtotal siempre empieza en cero.`
```

The later review reports that the subtotal always starts at zero on line 1 of the candidate file. The earlier review covered the same file and recorded zero findings.

## Unified command line

In the v2.0.0 candidate checkout, run `python3 -m code_review_orchestrator --help` from the repository root. No installation is needed. Use the same arguments with the new subcommand, or add `--help` for its options.

| Historical script | After `python3 -m code_review_orchestrator` |
| --- | --- |
| `find_review_runs.py` | `inventory` |
| `select_review_runs.py` | `select` |
| `compare_review_runs.py` | `compare` |
| `compare_review_history.py` | `history` |
| `plan_project.py` | `plan` |
| `prepare_project.py` | `prepare` |
| `plan_pr_review.py` | `plan-pr-review` |
| `review_diff.py` | `review-diff` |
| `inspect_run.py` | `inspect-run` |
| `inspect_project.py` | `inspect-project` |
| `export_runs.py` | `export-runs` |

From the v2.0.0 candidate checkout, read the approved sample as JSON

```bash
python3 -m code_review_orchestrator inspect-run --run examples/inspect_run/aprobada --format json
```

Use the unified CLI on the current branch for new commands. The v1.7.0 examples use the historical scripts shipped with that tag.

<a id="uso-desde-la-raíz-del-proyecto"></a>
<a id="cómo-funciona"></a>
<a id="roles-y-decisiones"></a>
<a id="planificación-y-llamadas-a-modelos"></a>
<a id="preparar-una-tarea-desde-un-plan-sin-modelo"></a>

## Choose a workflow

- **Evaluate a Python task.** Define the task and its acceptance tests. A developer agent proposes a change in a copy. An independent evaluator runs the tests under configured resource limits, and a reviewer examines the candidate and the recorded results. The controller limits attempts. A planner can draft the task for human review. [Project workflow (Spanish)](docs/orquestacion-proyectos.md) · [Planning (Spanish)](docs/planificacion-proyectos.md)
- **Review a diff.** Choose base and candidate commits, one to three Python, Java or C++ files, and explicit review criteria. Inspect the preview before authorizing a model review. The reviewer reads the source and patch without executing the candidate. The archived report records the findings and their locations. [Static review guide (Spanish)](docs/revision-diff.md)
- **Analyze saved reviews.** Find reports by candidate commit, selected file or report status. Compare two directly or save a pair, justify uncertain matches, follow findings across consecutive reviews, and copy a Markdown summary into a pull request. [Saved-review walkthrough (English)](docs/release-notes-v1.7.0.md)

<a id="guarda-tu-propia-pareja"></a>

## Save and reopen a pair

This example uses the saved-review tools included in v1.7.0. Run it in one Bash shell from the repository root. It keeps the demo files so you can repeat each step yourself.

```bash
work=$(mktemp -d)
demo="$work/revisión local"
python3 -B examples/compare_review_runs/demo.py --seleccion --output "$demo"
python3 -B find_review_runs.py --root "$demo/revisiones guardadas" \
  --inventory --selected-path 'src/informe final.py' --status informe_disponible \
  --format json > "$demo/inventory.json"
python3 -B select_review_runs.py --inventario "$demo/inventory.json" \
  --anterior 'revisiones guardadas/older' --posterior 'revisiones guardadas/later' \
  --guardar "$work/pair.json"
python3 -B compare_review_runs.py --seleccion "$work/pair.json" \
  --repo "$demo/repo.git" --format markdown
```

For your own collection, point `--root` at the saved reviews and `--repo` at the Git repository containing their commits. Save the inventory to a new file. Pick two distinct `registros[].directorio` values with status `informe_disponible` (report available), then give `--guardar` an unused plan filename. Each row represents a location. Copies have separate rows, and reviews of one candidate SHA can cover different files.

The plan stores absolute paths and SHA-256 fingerprints of the report artifacts the reader uses. You can move the plan. If a report moves, inventory its new location and select the pair again. If a fingerprint changes, reopening fails with exit code **2**, a diagnostic on stderr and empty stdout. The check detects changes since selection. Establishing authorship requires separate evidence. [Fingerprint coverage and exit codes](docs/release-notes-v1.7.0.md#save-and-reopen-a-comparison)

<a id="demo-sin-modelo"></a>
<a id="preparar-el-evaluador-aislado"></a>
<a id="revisar-una-pr-de-github"></a>
<a id="revisar-un-diff-local-sin-modelo"></a>

## Requirements by workflow

The inspector also ships with v1.6.0. From the v2.0.0 candidate checkout, use Python and its standard library to read the bundled synthetic evaluation.

```bash
python3 -B -m code_review_orchestrator inspect-run --run examples/inspect_run/aprobada
```

In the v1.7.0 checkout from the quick start, use the script shipped with that tag.

```bash
python3 -B inspect_run.py --run examples/inspect_run/aprobada
```

`aprobada` describes the saved run. `Consulta: completada (código 0)` means the inspector finished reading it. [Inspector examples (Spanish)](examples/inspect_run/README.md)

- **Analyze reports.** Discovery and selection need Python and the reports. For comparisons across different commits, keep the local Git objects so the comparator can verify coverage.
- **Run Python tests.** The supported evaluator paths require Linux, rootless Podman, subordinate UID/GID ranges, delegated cgroups v2 and a separately prepared image pinned by digest. The evaluator checks the controls before running tests without network access. The isolation applies to these evaluator paths. [Setup and limits (Spanish)](docs/aislamiento-evaluador-python.md)
- **Request a review or a plan.** Local diff previews use Git. Fetching initial PR metadata also needs GitHub access and `gh` with read access. Model calls require an authenticated Codex CLI and access to its service. For a static review, `--invoke-model` authorizes the call and `--output` names a new directory. [Credentials and environments (Spanish)](docs/credenciales-y-entornos.md)

<a id="evidencia-y-límites"></a>
<a id="intervención-humana-y-límites"></a>
<a id="resultados-reales-y-simulados"></a>
<a id="ampliación-a-ambos-casos-15-de-octubre-de-2026"></a>

## Evidence and limits

A partial inventory can still provide two verified reports. The plan records that the search was incomplete. Zero findings is a count for the files a completed review covered. An interrupted attempt can have an unknown count (`hallazgos: null`). A finding that disappears needs a separate behavioral check before you can call the defect fixed. Human decisions apply to the ordered pair they were made for. A history leaves a gap when the intervening review did not cover the file.

The demo uses synthetic data. For the code integrated in PR #71, the ordinary test job passed 1,039 tests and skipped 13 optional integrations. A separate job ran and passed all 13 real rootless Podman integrations. [Ordinary tests](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48333531571/job/148408201709) · [Podman integrations](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48333531571/job/148408202108) · [Earlier case studies (Spanish)](docs/historial.md#experimento-multicaso-del-15-de-octubre)

<a id="versiones-y-documentación"></a>

## Documentation and releases

Start with the [v1.7.0 release notes](docs/release-notes-v1.7.0.md) for the comparison rules and examples. The [detailed comparison guide (Spanish)](docs/comparar-revisiones.md) covers archived formats, matching rules and manual decisions. Earlier notes are available in Spanish for [v1.6.0](docs/notas-v1.6.0.md), [v1.5.0](docs/notas-v1.5.0.md), [v1.4.0](docs/notas-v1.4.0.md), [v1.3.0](docs/notas-v1.3.0.md) and [v1.2.0](docs/notas-v1.2.0.md). [Published releases](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases)
