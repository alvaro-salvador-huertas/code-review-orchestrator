# v2.0.0 — Migración de los scripts de la raíz a la CLI unificada

[English](release-notes-v2.0.0.md) · **Español**

**Cambio incompatible.** El candidato a v2.0.0 elimina once scripts Python de la raíz del repositorio y sus nombres de importación de nivel superior. Si una tarea programada llama a `inspect_run.py` o un programa Python importa `inspect_run`, actualiza la invocación antes de cambiar de checkout. La última versión estable publicada es [v1.7.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases/tag/v1.7.0).

## Migrar una automatización

Desde la raíz del **tag v1.7.0**, consulta en JSON el registro sintético incluido.

```bash
python3 -B inspect_run.py --run examples/inspect_run/aprobada --format json
```

Desde la raíz del **checkout candidato a v2.0.0**, ejecuta la misma consulta.

```bash
python3 -B -m code_review_orchestrator inspect-run --run examples/inspect_run/aprobada --format json
```

Ambos comandos terminan con código 0. En el JSON, `consulta.estado` vale `completada` y `ejecucion.estado` vale `aprobada`. En un script de terminal o una tarea programada, fija el directorio de trabajo en el checkout candidato y pasa los argumentos originales después del subcomando. En Python, cambia `from inspect_run import read_inspection` por `from code_review_orchestrator.inspection.run import read_inspection`. Revisa también las invocaciones con `python3 -m OLD_NAME`, `runpy` o `importlib` que carguen uno de los nombres o archivos retirados. [Las once equivalencias de terminal y Python](../CONTRIBUTING.md#migrating-root-scripts)

Entre v1.7.0 y este candidato también se trasladaron seis módulos de soporte. Si tu código importaba directamente utilidades de planificación, entrega, flujo de proyectos o diagnóstico de tiempos de espera, encontrarás sus implementaciones en `planning/`, `projects/` y `diff_review/` dentro del paquete. [Mapa del paquete](../CONTRIBUTING.md#package-map)

Para probar el recorrido de revisiones guardadas en el checkout candidato, ejecuta la demo sin conexión con Python 3.12 y Git.

```bash
python3 -B examples/compare_review_runs/demo.py --seleccion
```

La demo inventaría dos informes sintéticos, guarda el orden elegido y reabre la pareja. En el resumen Markdown aparece un hallazgo en la línea 1 de `src/informe final.py`.

## Reabrir una revisión congelada

Para reabrir una vista guardada de una PR, sitúate en el directorio del controlador archivado que contiene su `review_diff.py` original y sus dependencias. Asigna a `REVIEW_REPO` la ruta absoluta del repositorio Git que conserva los commits registrados y a `SAVED_PREVIEW` la ruta absoluta del JSON guardado. Ejecuta la consulta local.

```bash
python3 -B -E -s review_diff.py --repo "$REVIEW_REPO" --from-preview "$SAVED_PREVIEW"
```

Conserva juntos el comando original, sus fuentes y sus huellas. En la copia histórica verificada, el controlador cargó sus propias dependencias y reprodujo la revisión guardada. Una campaña sintética nueva usó el controlador empaquetado en `preparacion/fuentes/` y los objetos Git de `preparacion/repo.git` para sus ocho casos. [Evaluación de diffs congelada](evaluacion-review-diff.md)

## Evaluar un candidato autónomo

Para los contratos del inspector y CSV, pasa al evaluador protegido `--project` con la ruta del candidato. Ejecutará el `inspect_run.py` o `export_runs.py` de esa copia. Para evaluar la CLI empaquetada de un checkout, pasa `--unified-cli --project` con la ruta de ese checkout. Los candidatos autónomos superaron 14 pruebas de aceptación del inspector y 17 de CSV en Podman rootless. [Aceptación del inspector](../evals/tareas_reales/inspect_json/README.md) · [Aceptación CSV](../evals/tareas_reales/export_csv/README.md)

## Verificación

En el push a `main` de `8940b35` pasaron 1.042 pruebas ordinarias y se omitieron 13 integraciones opcionales. En el job separado de Podman rootless de la PR #77 pasaron las 13 integraciones sobre el mismo árbol Git, `56a55d58`. El workflow ejecuta ese job en las pull requests. [Pruebas ordinarias en main](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48770577427/job/149933358393) · [Integraciones rootless en la PR #77](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48766920647/job/149920878655)
