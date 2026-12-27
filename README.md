# Code Review Orchestrator

**See what code an AI reviewer would receive and what would be missing.**

[Español](README.es.md) · [Ubuntu](#optional-ubuntu-desktop-spanish) · [Demo](#try-the-demo) · [Your repo](#review-your-last-commit) · [Guides](#choose-a-workflow)

### Optional Ubuntu desktop (Spanish)

[Ubuntu downloads](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases) · [Build the package](packaging/README.md)

**[Watch the desktop demo · 38 seconds](https://alvarosalvadorhuertas.com/code-review-orchestrator/en.html#demo)**

The video uses a sample repository. The simulated report at the end comes from CRO’s built-in demo.

[![Watch CRO Desktop in action. The pricing.py patch shows a change to the order total.](https://alvarosalvadorhuertas.com/assets/projects/cro-desktop-demo-v2.3.0.webp)](https://alvarosalvadorhuertas.com/code-review-orchestrator/en.html#demo)

On **Ubuntu 24.04 amd64**, look for the CRO Desktop `.deb` in the release assets. The automatic ZIP and tar.gz downloads contain source code only. Open the package with the system installer, then press **Super** and search for **Code Review Orchestrator**. The installer may request permission and a connection to resolve dependencies.

Choose **Probar demo** and **Ver informe de ejemplo**. Click the finding’s line number to inspect its evidence in the file. The interface is in Spanish. The synthetic demo works without an account. [View the simulated report screenshot](docs/images/desktop-demo.png).

- **Inspect.** Use **Elegir repositorio** to open a repository root. CRO compares the latest commit with its first parent, excluding uncommitted edits. Check exclusions, select one to three files, ask a question and choose **Preparar vista**. Read the patch, both versions and the full review materials before deciding.
- **Save.** The private JSON contains complete files. To reopen it in read-only mode, use **Abrir vista** and select the JSON and the root containing both commits. For another review, prepare a new preview and check the commit IDs.
- **Revisar con IA** is optional. It requires a separate, authenticated [Codex CLI](https://developers.openai.com/codex/cli/) installation. Only **Autorizar y enviar una vez** authorizes sharing the selected full versions, patch, criterion, instructions and schema with the configured provider. This may consume quota. CRO creates a private record. It does not run the project or its tests. You decide whether the evidence is sufficient.

#### Try the candidate branch

The published **v2.3.0** installer and video show the earlier interface. To try these changes, run the desktop app from this branch using the source instructions below.

- **Two demos without an account.** Choose **Probar demo** for the subtotal or **Demo de 3 archivos** to trace a discount through checkout, shipping policy and tests. Open **Ver informe de ejemplo** and click the cited line. CRO checks the citation in a prewritten report. Neither demo uses AI, sends data or runs tests.
- **Switching folders.** Cancelling or failing to open a project or saved preview keeps your current review intact. You can retry the folder with the same JSON. Editing the question or selection invalidates the preview. Choosing **Inicio** cancels a pending opening. If you then keep your review, the pending project stays closed.
- **Comprobar Git** refreshes the status while keeping the inspected commits pinned. Staged edits, unstaged edits and new files stay out. The check skips submodules. If CRO cannot check safely, it displays **Estado desconocido**. **Actualizar comparación** loads the latest commit and its first parent. When the commits change, CRO keeps your draft question and any selected paths still eligible. Prepare a fresh preview and check the commit IDs before authorizing. Reopened previews remain read-only.
- **Review authorization.** If the Git status shown in the dialog changes, the attempt expires. Return to the preview and request a new review. Check both commit IDs and the warning before authorizing the pinned selection.
- **Pasted questions.** Each click on **Localizar** selects the next incompatible character and shows its position and Unicode code point. CRO treats an initial UTF-8 byte order mark as part of the question when the clipboard still exposes it. Ambiguous or undecodable text leaves the question unchanged. When available, **Revisar corrección** lets you compare the proposed text before applying it. Undo with Ctrl+Z. Edit direction controls and other sensitive characters by hand.

To uninstall, remove **cro-desktop** in your software manager. Projects, previews and reports remain in your home folder.

<details>
<summary>From source and optional user launcher</summary>

The CLI works without Qt. To run the GUI from a clone, use Python 3.12, Git and a graphical session with Qt’s X11 dependencies including `libxcb-cursor0`. The user launcher takes precedence over the system entry. Choose one method. Close the window to continue with the user installation.

```bash
data="${XDG_DATA_HOME:-$HOME/.local/share}"
mkdir -p -m 700 "$data/cro-desktop"
venv=$(mktemp -d "$data/cro-desktop/runtime.XXXXXXXX")
python3 -m venv "$venv"
"$venv/bin/python" -m pip install 'PySide6-Essentials>=6.8,<6.11'
"$venv/bin/python" cro gui
sha=$(git rev-parse HEAD)
"$venv/bin/python" tools/install_desktop.py install "$sha"
```

Keep the virtual environment in place. To remove the installed copy and menu entry, run `python3 "$data/cro-desktop/$sha/tools/install_desktop.py" remove` with the installation values above. This preserves the environment, projects and previews.

</details>

## From the terminal

Download or clone **this revision** and open the folder containing `cro`. Python 3.12 and Git are enough. Both commands work offline, without credentials. Output is in Spanish.

<a id="inicio-rápido-sin-credenciales"></a>
<a id="quick-start"></a>

### Try the demo

```bash
./cro demo
```

In the synthetic example, the subtotal changes from 1 to 0. If the ZIP lost execute permissions, run `python3 cro demo`. The [v2.1.0 release](docs/release-notes-v2.1.0.md) predates the launcher.

<details>
<summary>See the patch excerpt</summary>

```text
  | -subtotal = 1
  | +subtotal = 0
```

Run `./cro demo --full` for both versions, instructions and response schema. Nothing is saved.

</details>

<a id="review-a-change-in-your-own-repository"></a>

### Review your last commit

**Previews can expose private paths and complete files.** Neither command sends code, runs the candidate or calls a model.

```bash
./cro preview "../my project"
```

Replace the path with your Git working tree root. CRO compares the last commit with its first parent, leaving out uncommitted edits. Both commits must be available locally.

1. Check the exclusions. Choose one to three eligible files by number. If none qualify, stop.
2. Enter one question. CRO validates the content and shows an excerpt. Press **d** for details, **g** to save a private JSON or **s** to stop. Saving grants no permission to share.

## What can you check with one file?

In [PR #85](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/85), only one of five changed files was eligible. Choose a question before expanding the answer.

![Five changed files. Only plan_pr_review.py passes. Three files exceed 24 KiB and one has an unsupported extension.](docs/images/scope-pr85-en.svg)

<details>
<summary><strong>Can I check how the inspector presents exclusions?</strong></summary>

Yes, for the display logic. [The inspector](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/bd19da268e10f4b8ed9d4d4e80bef305a6ae06b3/code_review_orchestrator/planning/plan_pr_review.py#L167-L190) shows how the report distinguishes excluded paths from eligible files left unselected.

</details>

<details>
<summary><strong>Can I verify that each exclusion was correct?</strong></summary>

Stop here. [The classifier](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/bd19da268e10f4b8ed9d4d4e80bef305a6ae06b3/code_review_orchestrator/diff_review/review_diff.py#L355-L446) and two test files exceed the size limit. Inspect that logic separately or narrow the question to presentation.

</details>

Eligibility depends on metadata. Even a validated preview of every eligible file can leave out the evidence you need.

<a id="uso-desde-la-raíz-del-proyecto"></a>
<a id="cómo-funciona"></a>
<a id="roles-y-decisiones"></a>
<a id="planificación-y-llamadas-a-modelos"></a>
<a id="preparar-una-tarea-desde-un-plan-sin-modelo"></a>

## Choose a workflow

[Read a saved run with Python alone](#unified-command-line) · [Compare two simulated reports](#try-a-one-line-change) · [Inspect Booking](#inspect-a-local-change) · [Migration](#documentation-and-releases) · [Research](#evidence-and-limits) · [MIT](LICENSE)

**Guided preview.** Redirecting input or output lists paths only. Add `--all` for the whole inventory. In a terminal, press **v** at selection to list all paths. Only **g** saves a preview, in a new private directory under your home folder. Keep the original JSON and both Git commits. The printed command reopens it from the CRO root. For a merge, the first parent usually represents the branch that received the merge. A root commit has no parent and a shallow copy may be missing it.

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
- **Local diff previews** use Git. The limits are 24 KiB per version and 160 KiB for the combined materials. Fetching PR metadata also requires network access and `gh` with read access. Model calls require an authenticated Codex CLI and access to the service. For a static review, `--invoke-model` authorizes the call and `--output` names a new directory. [Credentials and environments](docs/credenciales-y-entornos.md)

<a id="demo-sin-modelo"></a>

## Unified command line

From the extracted ZIP or clone root, read a [bundled synthetic record](examples/inspect_run/README.md) with just Python 3.12 and its standard library.

```bash
python3 -B -m code_review_orchestrator inspect-run \
  --run examples/inspect_run/aprobada --format json
```

Expect exit code **0**. In the JSON, `consulta.estado` is `completada` because the inspector finished reading the record. `ejecucion.estado` is `aprobada` because that was the recorded outcome.

```bash
python3 -B -m code_review_orchestrator inspect-run \
  --run examples/inspect_run/fallo_agente --format json
```

The inspector also exits with **0** here. It successfully read a failed run. The record reports `fallo_agente` and `ejecucion.codigo_salida` is **3**.

Run `python3 -B -m code_review_orchestrator --help` to list commands. Add `--help` to a subcommand for its options.

## Inspect a local change

**Booking, PR #25.** This historical example needs a clone containing both commits. The ZIP alone lacks these objects. From the root of that clone, inspect the inventory.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . \
  --base 8e6415f117d1056f560801574297890d5ead9e17 \
  --candidate 9318c5b02c20daa7362194f40a2e4c2ee36ce38d \
  --list-files --explain-exclusions
```

Look for `booking_batch.py` under `elegibles_por_metadatos`. [Save the Booking preview](docs/release-notes-v2.1.0.md#try-it-locally) and see [when to stop on PR #85](docs/release-notes-v2.1.0.md#when-to-stop). Only one of its five paths passes the filter, leaving out the module that classifies exclusions.

**Using v2.0.0?** In the Booking block, replace `--explain-exclusions` with `--reviewable-only` and look for `archivos`. Reopen previews without `--format` for JSON. Exclusion details and text previews came later. [v2.0.0 guide](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/v2.0.0/docs/revision-diff.md)

<details>
<summary>Resolve commits and preview a price change with the advanced CLI</summary>

In Bash, stay at the Code Review Orchestrator root and set `repo` to the path of your project. You need Python 3.12 and Git. Even file names can be private.

Git resolves the latest commit and its first parent to full commit IDs. For a merge, the first parent is usually the previous tip of the branch that received the change. Uncommitted edits are outside this comparison.

```bash
repo='../mi proyecto'
tip=$(git -C "$repo" rev-parse \
  --verify 'HEAD^{commit}') &&
base=$(git -C "$repo" rev-parse \
  --verify "$tip^1") &&
project=(python3 -B -m
  code_review_orchestrator
  review-diff --repo "$repo") &&
"${project[@]}" \
  --base "$base" \
  --candidate "$tip" \
  --list-files --explain-exclusions
```

Stop if the inventory step fails. If Git cannot find the parent, check your history. A root commit has no parent and a shallow clone can omit it. Use a copy with both commits. For this listing, use local branch names or full commit IDs. Resolve expressions such as `HEAD~1` with Git first.

**Are the eligible files enough?** Suppose `precio.py` changes a price from 10 to 12 and `notas.md` records the agreed rate. The filter excludes the note by extension. If the agreed rate was 12, the change is correct. If it was 19, the change is wrong. Selecting only `precio.py` would show the same code in both cases.

To verify the rate, stop and consult the note. To check just the price change, adapt the file and criterion to your inventory. Stay in the same shell and keep the directory created by `mktemp` private. The terminal will show the patch and full sources, including unchanged lines.

```bash
out=$(mktemp -d) &&
printf 'out=%s\n' "$out" &&
"${project[@]}" \
  --base "$base" \
  --candidate "$tip" \
  --file precio.py \
  --criterion \
  'Describe the price change.' \
  --save-preview \
  "$out/view.json" &&
"${project[@]}" --format text \
  --from-preview "$out/view.json"
```

Keep the JSON created by `--save-preview` and the Git objects for both versions. Redirecting the display can lose the origin needed for replay. A preview grants no permission to send code. [Requirements for calling a reviewer](#requirements-by-workflow)

</details>

<a id="compare-two-reviews"></a>

<a id="try-a-one-line-change"></a>

## Compare two simulated reports

This separate example keeps the Git repository, reports and plan for reuse. Unlike `./cro demo`, it compares two **reports** against a common base. The finding is synthetic.

From the [extracted v2.1.0 ZIP](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/archive/refs/tags/v2.1.0.zip) or clone root, use Bash, Python 3.12, Git and `mktemp`. The ZIP includes an older guide. Follow this page instead.

The [demo](examples/compare_review_runs/demo.py) creates a repository and two synthetic reports in a fresh temporary directory. It runs offline without package installation, credentials or model calls. Note the path printed as `work` and stay in this shell. Stop on error. Output is in Spanish.

```bash
work=$(mktemp -d) &&
printf 'work=%s\n' "$work" &&
src=examples/compare_review_runs &&
python3 -B "$src/demo.py" \
  --seleccion --output "$work/demo"
```

Look for **Hallazgos nuevos** (new findings). The demo saves and reopens a comparison plan. The earlier report (`older`) recorded no findings. The second report (`later`) says the subtotal always starts at zero. This is a simulated observation. What changed in the code?

<details>
<summary>Inspect input-2 and input-3 manually, then reopen the saved materials</summary>

### Check the scope

Each report compared its candidate with the same base (`input-1`). Now compare the two candidates, `input-2` and `input-3`, **directly**.

```bash
review=(python3 -B -m
  code_review_orchestrator
  review-diff
  --repo "$work/demo/repo.git")
change=(--base input-2
        --candidate input-3)
"${review[@]}" "${change[@]}" \
  --list-files --explain-exclusions
```

One path changed, `src/informe final.py`, and none were excluded. It appears in `elegibles_por_metadatos` because it passes the [metadata filter](docs/revision-diff.md#entender-qué-rutas-quedan-fuera). `sin_propuesta` means the inventory was built without consulting a selection. Content validation comes later.

### Read what you would share

Select the file with `--file` and set a criterion with `--criterion`. `--save-preview` validates the materials and saves the preview without printing it. The second command opens the JSON as text. **The preview may contain private information**, including unchanged lines.

Search your terminal for `Parche` (patch). Look for `-subtotal = 1` and `+subtotal = 0`. Then check both complete versions under `Versiones completas`. [Optional navigation with `less`](docs/revision-diff.md#navegar-por-vistas-largas-con-less)

```bash
"${review[@]}" "${change[@]}" \
  --file 'src/informe final.py' \
  --criterion \
  'Check the initial subtotal.' \
  --save-preview \
  "$work/view.json" &&
"${review[@]}" --format text \
  --from-preview "$work/view.json"
```

**Stop here.** “Vista previa validada localmente · sin dictamen” means the materials passed validation. There is no verdict. No candidate code or tests ran. You decide whether the evidence is sufficient to request a separate review. [Reopen the comparison and preview](#reopen-the-demo).

### Reopen the demo

The system may clear temporary directories. Keep the preview JSON, repository and reports in place. The plan stores absolute paths to the reports. In a new shell, return to the controller root and set `work` to the path you noted.

```bash
python3 -B -m code_review_orchestrator compare \
  --seleccion "$work/demo/pareja.json" \
  --repo "$work/demo/repo.git" --format markdown &&
python3 -B -m code_review_orchestrator review-diff \
  --repo "$work/demo/repo.git" \
  --from-preview "$work/view.json" --format text
```

The first command verifies the report fingerprints and reproduces the comparison. The second validates the saved preview again against the demo repository.

</details>

<a id="guarda-tu-propia-pareja"></a>

## Save and reopen a pair

Run the [two-report demo](#try-a-one-line-change) first and keep `work` set. The original inventory (`inventario.json`) lists `later` before `older` alphabetically. Choose `older` as the earlier report and `later` as the later one. This block creates a separate inventory and plan once per directory.

```bash
test -n "${work:-}" &&
demo="$work/demo" &&
test -d "$demo/revisiones guardadas" &&
test ! -e "$demo/inventory.json" &&
test ! -e "$work/pair.json" &&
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

If the block stops without printing anything, check `work` or start a fresh demo. The last command reads `$work/pair.json`. Its Markdown should show the same subtotal finding. The two relative report paths passed to `select` start at the directory containing `inventory.json`.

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

<a id="evidencia-y-límites"></a>
<a id="intervención-humana-y-límites"></a>
<a id="resultados-reales-y-simulados"></a>
<a id="ampliación-a-ambos-casos-15-de-octubre-de-2026"></a>

## Evidence and limits

- **Discovery.** Exit code **0** means the query completed for recognizable records, even with no matches. **1** means partial results. Check `incidencias` and, for inventories, `sin_clasificar`. You can select two verified, available reports from a partial inventory. The plan retains that status.
- **Interpretation.** Zero findings is a known count. An interrupted attempt has an unknown count (`hallazgos: null`). Without the archived materials, the file selection is also unknown (`archivos: null`). If a finding disappears, verify the behavior before concluding that the defect was fixed.
- **Comparison.** The two-report demo’s final `compare` command returns **0** by default. With [`--ci`](docs/comparar-revisiones.md#usar-el-resultado-en-ci), a later-only finding in comparable scope returns **1**. Uncertainty or a scope difference takes precedence and returns **2** with the comparison on stdout.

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
