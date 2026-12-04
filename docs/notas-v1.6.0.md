# v1.6.0 · Revisa dos ramas antes de abrir una PR

Puedes ver qué ha cambiado entre dos ramas de tu clon, elegir los archivos y
criterios que quieres revisar y guardar una vista antes de subir la rama.
Si prefieres describir en castellano lo que te preocupa, puedes inspeccionar
y editar la selección que proponga el planificador.

## Elige los archivos

Desde la raíz del orquestador, define `REPO` con la ruta a un clon completo.
Usa nombres nuevos para los archivos de salida de ambos recorridos.
El ejemplo compara las ramas locales `main` y `mi-rama`. Git compara
directamente las dos puntas. Si han divergido, verás también los cambios
exclusivos de la base. Con `--pr-url`, la comparación empieza en el ancestro
común y termina en el candidato. [PR #58](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/58)

```bash
python3 -B review_diff.py --repo "$REPO" --base main --candidate mi-rama \
  --list-files --reviewable-only
```

El listado filtrado muestra las rutas elegibles con su estado y los dos SHA
completos. Puede devolver más de tres rutas. Para una vista eliges de una a
tres con `--file`. [PR #61](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/61)

Elige una ruta que figure en `archivos`. Si aparece
`src diario/informe final.py`, cópiala entre comillas para que llegue como
un solo argumento. Los espacios interiores, incluso dos seguidos, forman
parte del nombre. [PR #62](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/62)

```bash
python3 -B review_diff.py --repo "$REPO" --base main --candidate mi-rama \
  --file 'src diario/informe final.py' --criterion 'Comprueba que el informe conserva el orden de los resultados.' \
  --save-preview vista-manual.json
python3 -B review_diff.py --repo "$REPO" --from-preview vista-manual.json
```

El listado, el guardado y la reapertura usan Git local. Al guardar, la vista
fija los SHA en `diff_local.base` y `diff_local.candidato`. Al reabrir,
recuperas los textos y el diff de esos commits aunque muevas una rama,
siempre que el clon conserve los objetos. [PR #59](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/59)

## Describe qué quieres revisar

Sobre las mismas ramas, `propose` fija ambos SHA. `--invoke-planner` autoriza
una llamada al planificador con tu petición y el inventario de rutas elegibles
con sus estados. Los textos y diffs se incorporan después, al preparar la
vista. [PR #60](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/60)

```bash
python3 -B plan_pr_review.py propose --repo "$REPO" --base main --candidate mi-rama \
  --request 'Revisa si el informe final conserva el orden de los resultados.' \
  --invoke-planner --save-proposal propuesta-informe.json
cat propuesta-informe.json
```

Si `plan.pregunta` vale `null`, inspecciona `plan.archivos` y `plan.criterios`.
Puedes editarlos antes de preparar la vista. Si hay una pregunta, usa
`answer` sobre la propuesta guardada y pasa la propuesta aclarada al siguiente
comando cuando contenga un plan cerrado. [Responder a una pregunta guardada](revision-diff.md#responder-a-una-pregunta-guardada)

```bash
python3 -B plan_pr_review.py preview --repo "$REPO" \
  --from-proposal propuesta-informe.json --save-preview vista-planificada.json
python3 -B review_diff.py --repo "$REPO" --from-preview vista-planificada.json
```

`preview` y `--from-preview` usan Git local. Tras inspeccionar la vista,
enviar sus materiales al revisor requiere otra autorización con
`--invoke-model` y un directorio nuevo indicado con `--output`.

## Qué se comprobó

- En dos ramas divergentes, el listado mostró cinco rutas elegibles. La
  selección manual y un planificador simulado eligieron el mismo archivo.
  Después de avanzar la rama candidata, ambas vistas recuperaron los SHA y
  los textos originales con `gh` deshabilitado.
- En el push a `main` del merge de la PR #62, la suite ordinaria registró
  959 pruebas correctas, 13 omitidas y 0 fallidas. [Suite ordinaria del merge](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/47336163332/job/145051962582)
- El job dedicado de la PR #62 ejecutó las 13 integraciones reales de Podman
  rootless, con 13 correctas, 0 omitidas y 0 fallidas. [Podman rootless de la PR](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/47334186054/job/145045214566)
