# v2.1.0 — Inspect review scope and saved previews before sharing code

**English** · [Español](notas-v2.1.0.md)

Which changes would a reviewer miss? What code would you share? Two local checks help you decide whether to proceed.

- **Explain exclusions** ([#85](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/85)). Add `--explain-exclusions` to a local `review-diff --list-files` comparison. The JSON shows which paths pass the metadata filter and the first reason for each exclusion. For a saved proposal, use `plan-pr-review inspect --repo REPO --from-proposal PROPOSAL --explain-exclusions`. A completed plan distinguishes selected paths from other eligible paths. With a pending question, the selection is unknown.
- **Read a saved preview** ([#84](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/84)). Use `review-diff --repo REPO --from-preview VIEW --format text` to validate the saved comparison against local Git. Read the requested settings, criteria, patches, complete selected versions, instructions and response schema. Inspection runs no candidate code or tests, calls no model and creates no review record.

## Try it locally

Use Bash, `mktemp`, Python 3.12 and Git from the root of this checkout. You need the commits from [#25](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/25). If you downloaded a source archive, stay in its root and replace each `--repo .` with `--repo "$REPO"`, where `REPO` points to a clone of this project with the required history. No credentials are needed. The CLI reports results in Spanish.

Even file names can be private. Check the inventory before choosing files.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . \
  --base 8e6415f117d1056f560801574297890d5ead9e17 \
  --candidate 9318c5b02c20daa7362194f40a2e4c2ee36ce38d \
  --list-files --explain-exclusions
```

Look for `booking_batch.py` under `elegibles_por_metadatos`. Save a preview with three criteria and reopen it locally. Keep the temporary directory private.

```bash
revision=(
  --repo .
  --base 8e6415f117d1056f560801574297890d5ead9e17
  --candidate 9318c5b02c20daa7362194f40a2e4c2ee36ce38d
  --file booking_batch.py
  --criterion 'Conservar el comportamiento de la CLI y sus diagnósticos.'
  --criterion 'Conservar la lectura UTF-8 estricta y el rechazo de JSON no válido.'
  --criterion 'No escribir resultados parciales si una consulta posterior falla.'
)
directorio=$(mktemp -d) &&
python3 -B -m code_review_orchestrator review-diff "${revision[@]}" \
  --save-preview "$directorio/vista.json" &&
python3 -B -m code_review_orchestrator review-diff --repo . \
  --from-preview "$directorio/vista.json" --format text
```

**Stop at the preview.** Look for `Privacidad` and check the patch and both complete versions, including unchanged lines. `Vista previa validada localmente · sin dictamen` means that the materials were validated. There is no review verdict. Keep the JSON created by `--save-preview`. Redirecting the display can lose the origin needed for replay.

## When to stop

Does [#85](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/85) classify oversized files correctly and show the reason against the right path? Inspect that change with both commits available locally.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . \
  --base 24c230bb9637148434007f11ad311ef5c3af1d4e \
  --candidate bd19da268e10f4b8ed9d4d4e80bef305a6ae06b3 \
  --list-files --explain-exclusions
```

Of five changed paths, only `plan_pr_review.py` is eligible. The state is `sin_propuesta` because the listing has no proposed selection. You could inspect how that module presents the result. The classifier in `review_diff.py` and both test files exceed the size limit. The Markdown guide has an unsupported extension. Stop or narrow the question to how the inspector presents the result. That leaves classification unverified.

## Upgrading from v2.0.0

- Keep the unified module CLI. No new runtime dependency or migration of saved data is required. With [v2.0.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/v2.0.0/docs/revision-diff.md), use `--list-files --reviewable-only` and reopen previews without `--format` for JSON. Both continue to work here. Help and usage text have changed.
- On replay, `--format json` explicitly requests the default display. Both explicit formats are for inspection only. Omitting the format alone still inspects the preview. Authorizing a separate review requires omitting the format and supplying both `--invoke-model` and `--output` with a new directory. That call needs an authenticated Codex CLI, service access and permission to share the materials. Planning requires its own authorization.
- Keep the original reports, Git objects and any required local provider settings. Local validation cannot establish current GitHub state or effective model settings. Retain the original controller for evaluation campaigns that check frozen source hashes.
- Use UTF-8 for the explained JSON. For a Git name that cannot be decoded as UTF-8, `ruta` is `null` and `ruta_bytes_hex` preserves every byte.

Eligibility checks metadata. Preparing a preview also checks content and the combined budget. The [static review guide](revision-diff.md) covers the unchanged limits of three selected files per review (including additions and deletions), 24 KiB per version and 160 KiB of serialized materials. Supported extensions remain `.py`, `.java`, `.cpp`, `.h` and `.hpp`.

## Research, documentation and CI

- [#80](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/80) updated both entry guides after v2.0.0. See the [migration table](../CONTRIBUTING.md#migrating-root-scripts) for older scripts.
- [#81](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/81) added an [offline evaluation](../evals/review_scope/README.md) using frozen synthetic predictions. In the primary comparison, greedy coverage and round-robin fusion each recovered the full required set in 2 of 48 three-path cases. Production file selection is unchanged.
- [#82](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/82) raised the ordinary CI job timeout from ten to twelve minutes. Tests still run sequentially with more time to finish. [#83](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/83) documents [why the faster local prototypes were rejected](engineering/test-suite-performance/README.md).

At [`348cb0e` on main](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/50299264647), the ordinary suite discovered 1,100 tests. Of those, 1,087 passed and 13 opt-in integrations were skipped. Those same 13 passed in the separate rootless Podman job on [PR #85](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/50280212094) with the same tree. This evidence applies to that tree. Verify any later documentation candidate and release separately.
