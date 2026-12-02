# v1.5.0 · Planifica una revisión de PR en castellano

Puedes describir qué quieres comprobar en una pull request, inspeccionar los
archivos y criterios que propone el planificador y preparar una vista local del
cambio. Si el planificador necesita una aclaración, puedes responderle en
castellano y continuar sobre los mismos commits, aunque la PR haya avanzado.

## De la petición a la vista

Desde la raíz del orquestador, define `REPO` con la ruta al clon completo del
proyecto y `PR_URL` con la URL de su PR. Usa nombres nuevos para las salidas y
un directorio físico para las propuestas. `propose` consulta los SHA con `gh`
en lectura y calcula el inventario con Git local. `--invoke-planner` autoriza
una llamada con la petición y las rutas elegibles con sus estados. Los textos
y diffs se incorporan después, al preparar la vista. [PR #54](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/54)

```bash
python3 -B plan_pr_review.py propose --repo "$REPO" --pr-url "$PR_URL" \
  --request 'Revisa el cambio de unidad al intercambiar planos entre aplicaciones.' \
  --invoke-planner --save-proposal propuesta.json
cat propuesta.json
```

**Si hay un plan** (`plan.pregunta` vale `null`), inspecciona las rutas y los
criterios de `propuesta.json`. Puedes editarlos antes de preparar la vista.

```bash
python3 -B plan_pr_review.py preview --repo "$REPO" \
  --from-proposal propuesta.json --save-preview vista.json
```

**Si hay una pregunta**, lee `plan.pregunta`. Por ejemplo, si pregunta por la
dirección del intercambio, responde sobre la propuesta guardada. `answer`
reconstruye el inventario con Git local y requiere autorización para una nueva
llamada al planificador. [PR #55](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/55)

```bash
python3 -B plan_pr_review.py answer --repo "$REPO" --from-proposal propuesta.json \
  --answer 'Al exportar. La otra aplicación abre el plano con una unidad distinta.' \
  --invoke-planner --save-proposal propuesta-aclarada.json
cat propuesta-aclarada.json
```

Si hay otra pregunta, puedes autorizar otro `answer` con esa propuesta como
entrada y un nombre de salida nuevo. Cuando `propuesta-aclarada.json` contenga
un plan cerrado, prepara su vista.

```bash
python3 -B plan_pr_review.py preview --repo "$REPO" \
  --from-proposal propuesta-aclarada.json --save-preview vista.json
```

En ambos recorridos, `preview` y la siguiente inspección usan únicamente Git
local y los SHA guardados. La revisión del código requiere un paso posterior
con autorización explícita mediante `--invoke-model`. [Guía de revisión](revision-diff.md#responder-a-una-pregunta-guardada)

```bash
python3 -B review_diff.py --repo "$REPO" --from-preview vista.json
```

## Si prefieres elegir los archivos

- Con `review_diff.py --pr-url`, `--list-files` muestra todas las rutas
  cambiadas y sus estados, incluidas las de archivos ajenos a los lenguajes
  revisables. Después puedes elegir hasta tres rutas con `--file`. [PR #52](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/52)
- Puedes combinar altas, bajas y modificaciones de Python (`.py`), Java
  (`.java`) y C++ (`.cpp`, `.h`, `.hpp`) en una revisión de PR o entre
  dos commits. En un alta se puede citar el candidato y en una baja, la base.
  Cada cita debe corresponder a una línea existente del archivo y lado
  indicados. [PR #51](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/51) · [PR #53](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/53)
- Al generar una vista con `--pr-url`, la nueva opción `--save-preview vista.json`
  guarda el JSON directamente en un archivo nuevo. Para volver a abrirlo,
  `--from-preview vista.json` ya estaba disponible en v1.4.0. [PR #50](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/50) · [Notas de v1.4.0](notas-v1.4.0.md)

## Qué se comprobó

- **CI de la PR #55.** La suite ordinaria registró 945 pruebas correctas,
  13 omitidas y 0 fallidas. El job de integración real de Podman rootless
  ejecutó esos 13 casos por separado, con 13 correctos, 0 omitidos y 0 fallidos.
  [Suite ordinaria](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/46897945288/job/143519331130) · [Podman rootless](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/46897945288/job/143519330384)
- **Planificación en castellano.** En los seis casos evaluados, las tres
  peticiones claras dieron tres planes con archivos pertinentes y criterios
  comprobables. De las dos peticiones ambiguas, una produjo una pregunta útil
  sobre importación o exportación (PR-05) y la otra agotó el plazo (PR-04).
  En el sexto caso, la CLI superó el control técnico al rechazar una PR sin
  rutas elegibles antes de llamar al planificador.
- **Segundo turno de PR-05.** Tras aclarar que el problema aparecía al
  exportar, el intento real de `answer` también agotó el plazo de 300 segundos
  y terminó sin propuesta. El recorrido `answer → plan → preview` se verificó
  con un planificador simulado. La vista conservó los criterios del plan y
  los commits originales después de que avanzara la PR.
