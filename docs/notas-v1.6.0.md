# v1.6.0 · Revisa dos ramas antes de abrir una PR

Puedes ver qué ha cambiado entre dos ramas de tu clon, elegir los archivos y
criterios que quieres revisar y guardar una vista antes de subir la rama.
Si prefieres describir en castellano lo que te preocupa, puedes inspeccionar
y editar la selección que proponga el planificador.

## Elige los archivos

Desde la raíz del orquestador, define `REPO` con la ruta a un clon completo.
Usa nombres nuevos para los archivos de salida de ambos recorridos.
El ejemplo compara las ramas locales `main` y `mi-rama`. Por defecto,
Git compara directamente las dos puntas. Si las ramas han divergido,
el listado incluye los cambios exclusivos de la base. [PR #58](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/58)

```bash
python3 -B review_diff.py --repo "$REPO" --base main --candidate mi-rama \
  --list-files --reviewable-only
```

Para ver qué cambió en `mi-rama` desde que se separó de `main`, usa las
mismas ramas con `--merge-base`. El listado conserva los SHA de las puntas en
`base` y `candidato` y muestra en `ancestro_comun` desde qué commit compara.
El modo `--pr-url` también compara desde el ancestro común. [PR #64](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/64)

```bash
python3 -B review_diff.py --repo "$REPO" --base main --candidate mi-rama \
  --list-files --reviewable-only --merge-base
```

En el ejemplo, `solo-base.py` se añadió solo en `main` después de la
divergencia. Figura como `eliminado` entre puntas porque está en `main` y
falta en `mi-rama`. Con `--merge-base` desaparece del listado porque falta
tanto en el ancestro común como en la candidata.

El listado filtrado muestra las rutas elegibles con su estado y los dos SHA
completos. Puede devolver más de tres rutas. Para una vista eliges de una a
tres con `--file`. [PR #61](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/61)

Elige una ruta que figure en `archivos`. Si aparece
`informe final.py`, cópiala entre comillas para que llegue como
un solo argumento. Los espacios interiores, incluso dos seguidos, forman
parte del nombre. [PR #62](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/62)

```bash
python3 -B review_diff.py --repo "$REPO" --base main --candidate mi-rama \
  --file 'informe final.py' --criterion 'Comprueba que el informe conserva el orden de los resultados.' \
  --save-preview vista-manual.json
python3 -B review_diff.py --repo "$REPO" --from-preview vista-manual.json
```

El listado, el guardado y la reapertura usan Git local. Al guardar, la vista
fija los SHA en `diff_local.base` y `diff_local.candidato`. Al reabrir,
recuperas los textos y el diff de esos commits aunque muevas una rama,
siempre que el clon conserve los objetos. [PR #59](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/59)

## Describe qué quieres revisar

Sobre las mismas ramas, `propose --merge-base` fija ambos SHA y el ancestro
común. `--invoke-planner` autoriza una llamada al planificador con tu petición
y el inventario de rutas elegibles con sus estados. Los textos y diffs se
incorporan después, al preparar la vista. [PR #60](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/60)

```bash
python3 -B plan_pr_review.py propose --repo "$REPO" --base main --candidate mi-rama \
  --merge-base --request 'Revisa el valor del informe final y el cambio del cálculo.' \
  --invoke-planner --save-proposal propuesta-informe.json
python3 -B plan_pr_review.py inspect --repo "$REPO" --from-proposal propuesta-informe.json
```

En la salida de `inspect`, `seleccionadas` enumera las rutas elegidas para
la revisión y `fuera_de_seleccion` muestra las demás rutas elegibles. Ambas listas
incluyen el estado de cada ruta. En la propuesta de ejemplo se seleccionaron
`informe final.py` y `cambio.py` y quedaron fuera `anterior.py`,
`auxiliar  diario.py` y `pruebas.py`. En `criterios` se leen los textos en
el orden guardado, «Revisar el valor del informe.» y «Comprobar el cambio del
cálculo.». Puedes editar la propuesta antes de preparar la vista.

Si hay una pregunta pendiente, `seleccionadas` y `fuera_de_seleccion` valen
`null` porque todavía no hay una selección cerrada a partir de la cual
calcular las exclusiones. Usa `answer` sobre la propuesta guardada y pasa la
propuesta aclarada al siguiente comando cuando contenga un plan cerrado.
[Responder a una pregunta guardada](revision-diff.md#responder-a-una-pregunta-guardada)

```bash
python3 -B plan_pr_review.py preview --repo "$REPO" \
  --from-proposal propuesta-informe.json --save-preview vista-planificada.json
python3 -B review_diff.py --repo "$REPO" --from-preview vista-planificada.json
```

`preview` y `--from-preview` usan Git local. Tras inspeccionar la vista,
enviar sus materiales al revisor requiere otra autorización con
`--invoke-model` y un directorio nuevo indicado con `--output`.

## Qué se comprobó

- En el fixture divergente, el listado filtrado mostró seis rutas entre puntas
  y cinco desde el ancestro común. El doble del planificador seleccionó dos
  de las cinco y `inspect` mostró las otras tres. Tras mover las ramas, la
  reapertura de la vista planificada recuperó los mismos materiales,
  instrucciones y esquema con Git local.
- El job `tests` se completó correctamente en el push a `main` del merge de
  la PR #64. [Tests del push a main](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/47398057480/job/145268773467)
- La integración real de Podman rootless pasó en la PR #64. El workflow del
  push a `main` omite ese job. [Podman rootless de la PR #64](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/47395126922/job/145258514457)
