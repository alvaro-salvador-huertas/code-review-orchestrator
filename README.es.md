# Code Review Orchestrator

[English](README.md) · **Español**

[Última versión estable · v1.7.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases/tag/v1.7.0) · [Notas publicadas de v1.7.0](docs/notas-v1.7.0.md)

¿Cómo decides si incorporar un cambio propuesto por un agente? En tareas Python acotadas, el controlador trabaja sobre copias, separa al desarrollador del evaluador y del revisor, y conserva las pruebas y decisiones de cada intento. También permite planificar una tarea y revisar un diff de Python, Java o C++ sin ejecutar el cambio. Una persona elige el alcance y decide qué incorporar.

Desde v1.7.0 puedes volver sobre esas revisiones estáticas: descubrir qué archivos se revisaron, elegir dos informes y seguir sus hallazgos aunque cambien las líneas o el alcance. Consulta las [notas publicadas de v1.7.0](docs/notas-v1.7.0.md).

## Inicio rápido sin credenciales

Clona el repositorio público en el tag v1.7.0 y entra en su directorio. Este paso requiere conexión.

```bash
git clone --branch v1.7.0 https://github.com/alvaro-salvador-huertas/code-review-orchestrator.git
cd code-review-orchestrator
```

Desde la raíz del clon, ejecuta la demo con Python 3.12 y Git local.

> **Nota de versión:** Esta demostración está disponible desde [v1.7.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases/tag/v1.7.0).

```bash
python3 -B examples/compare_review_runs/demo.py --seleccion
```

La [demo](examples/compare_review_runs/demo.py) crea dos informes sintéticos en un directorio temporal. `later` aparece primero en el inventario, pero la elección guardada usa `older` como **anterior** y `later` como **posterior**. Al reabrir el plan, el resumen Markdown señala el subtotal de `src/informe final.py` como hallazgo solo posterior. Se puede ejecutar sin conexión, credenciales, modelos ni Podman. [Guía de comparación](docs/comparar-revisiones.md)

Para migrar al candidato v2.0.0, consulta las [notas de migración](docs/notas-v2.0.0.md) y la [tabla de scripts, subcomandos e imports de Python](CONTRIBUTING.md#migrating-root-scripts).

## Demo sin modelo

El inspector también está disponible en v1.6.0. Desde el checkout candidato a v2.0.0, usa Python y su biblioteca estándar para leer un registro de evaluación incluido en el clon.

```bash
python3 -B -m code_review_orchestrator inspect-run --run examples/inspect_run/aprobada
```

En el checkout del tag v1.7.0 del inicio rápido, usa el script incluido en ese tag.

```bash
python3 -B inspect_run.py --run examples/inspect_run/aprobada
```

`aprobada` describe el resultado archivado. `Consulta: completada (código 0)` es el resultado de leerlo ahora. Los datos son sintéticos. [Otros estados y salida JSON](examples/inspect_run/README.md)

## Uso desde la raíz del proyecto

| Quiero… | Por dónde empezar | Qué necesito |
|---|---|---|
| Convertir una petición en un borrador de tarea | [Planificar alcance, preguntas y criterios](docs/planificacion-proyectos.md) y [preparar el paquete desde un plan](docs/preparacion-tareas.md) | La planificación con modelo requiere Codex CLI, autenticación y servicio. La preparación desde un plan guardado es local. |
| Evaluar un cambio Python con pruebas independientes | [Orquestación de proyectos](docs/orquestacion-proyectos.md) y [configuración de tareas](docs/tareas-configurables.md) | Linux y el evaluador Podman preparado. Las etapas que piden desarrollo o revisión necesitan además acceso al modelo. |
| Revisar código sin ejecutarlo | [Preparar una vista de ramas locales o una PR](docs/revision-diff.md) | Git y los objetos del cambio. Consultar una PR requiere red y `gh` con acceso de lectura. Invocar al revisor requiere autorización explícita y acceso a Codex. |
| Localizar y comparar informes ya guardados | [Inventario, selección y reapertura](docs/comparar-revisiones.md#guardar-una-pareja-del-inventario-y-repetir-la-comparación) | Descubrir y elegir solo requiere Python. Para comprobar cobertura entre commits distintos pueden hacer falta sus objetos Git locales. |
| Resolver una duda, seguir un hallazgo o preparar el texto de una PR | [Decisiones para una pareja](docs/comparar-revisiones.md#resolver-parejas-indeterminadas) e [historial por pasos](docs/comparar-revisiones.md#seguir-un-historial-de-tres-o-más-revisiones) | Informes en el orden elegido. El comparador escribe Markdown en stdout para que lo revises y compartas. |

## CLI unificada

En el checkout candidato a v2.0.0, ejecuta `python3 -m code_review_orchestrator --help` desde la raíz. No requiere instalación. Usa los mismos argumentos con el nuevo subcomando o añade `--help` para consultar sus opciones.

| Script histórico | A continuación de `python3 -m code_review_orchestrator` |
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

Para consultar en JSON el ejemplo aprobado desde el checkout candidato, ejecuta

```bash
python3 -m code_review_orchestrator inspect-run --run examples/inspect_run/aprobada --format json
```

Usa la CLI unificada para las nuevas invocaciones en la rama actual. Los ejemplos de v1.7.0 usan los scripts históricos de ese tag.

## Guarda tu propia pareja

Este ejemplo utiliza las herramientas incluidas en v1.7.0. En Bash conserva los datos de la demo, consulta la colección y crea un plan nuevo. Ejecútalo desde la raíz del clon en la misma terminal.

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

Con informes propios, apunta `--root` a su colección y `--repo` al clon que contiene los commits revisados. Usa un archivo nuevo para el inventario y un destino libre para el plan. Elige dos valores de `registros[].directorio`. Cada fila identifica una ubicación. Puede haber copias y un candidato puede tener varios informes. `--selected-path` exige la ruta archivada exacta. Para un candidato conocido, usa el [buscador de v1.7.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/v1.7.0/find_review_runs.py) con `--root COLECCIÓN --candidate SHA` y su SHA completo. Los filtros de ruta y estado y el JSON que consume el selector pertenecen al modo inventario.

Una búsqueda completa puede devolver cero filas y código **0**. Con **1**, se conservan las coincidencias verificadas. Consulta `incidencias` y `sin_clasificar` antes de dar la búsqueda por exhaustiva. Puedes guardar dos ubicaciones distintas con `informe_disponible` que figuren entre las filas verificadas de un inventario parcial. Cero hallazgos es el recuento de un informe disponible. En un intento interrumpido, `hallazgos: null` expresa que se desconoce el recuento.

Puedes mover el plan. Fija las rutas absolutas de los informes y comprueba sus huellas al reabrirlos. Si mueves uno, vuelve a inventariar y elegir. Un error de identidad produce código **2**, diagnóstico en stderr y stdout vacío. La huella comprueba cambios en los artefactos leídos desde la elección. La autoría del plan requiere garantías externas. [Archivos cubiertos, decisiones y códigos de `--ci`](docs/comparar-revisiones.md)

## Cómo funciona

<a id="roles-y-decisiones"></a>
<a id="planificación-y-llamadas-a-modelos"></a>
<a id="preparar-una-tarea-desde-un-plan-sin-modelo"></a>

**Evaluar una tarea.** Una persona fija el contrato y las pruebas. El controlador comprueba la partida, el desarrollador propone cambios en una copia y el evaluador registra los resultados. El revisor examina la entrega y su evidencia. El presupuesto limita los intentos y la incorporación requiere decisión humana. [Flujo y presupuestos](docs/funcionamiento.md)

<a id="preparar-el-evaluador-aislado"></a>

**Ejecutar pruebas Python.** Los recorridos aislados requieren Linux, Podman rootless, rangos subordinados de UID/GID y cgroups v2 con delegación. `python_evaluator.py prepare` descarga la imagen fijada por digest. `check` verifica los controles efectivos antes de usarla. La evaluación funciona sin red y se detiene si falta algún control requerido. La frontera cubre las pruebas de los puntos de entrada documentados. Los agentes y scripts invocados directamente tienen otras condiciones de ejecución. [Preparación, cuotas y límites](docs/aislamiento-evaluador-python.md)

<a id="revisar-una-pr-de-github"></a>
<a id="revisar-un-diff-local-sin-modelo"></a>

**Revisar un diff.** La vista previa fija los commits, de uno a tres archivos y los criterios. Puedes inspeccionarla antes de autorizar el envío al revisor. La revisión estática conserva sus observaciones y citas sin ejecutar el código. También existe una vista de instantánea para C++. [Revisión estática](docs/revision-diff.md) · [Entornos y credenciales](docs/credenciales-y-entornos.md)

## Evidencia y límites

<a id="resultados-reales-y-simulados"></a>
<a id="intervención-humana-y-límites"></a>
<a id="ampliación-a-ambos-casos-15-de-octubre-de-2026"></a>

- El comparador distingue coincidencias, observaciones solo posteriores, observaciones que dejan de verse y casos indeterminados. Un informe con cero hallazgos solo describe lo que registró en su alcance. Para acreditar una corrección hacen falta pruebas del comportamiento afectado.
- Las decisiones humanas llevan justificación y se vinculan al par ordenado. El historial encadena correspondencias confirmadas entre vecinos y deja visibles los huecos de cobertura. [Guía del historial](docs/comparar-revisiones.md#seguir-un-historial-de-tres-o-más-revisiones)
- La PR #71 verificó el código integrado con 1.039 pruebas ordinarias correctas y 13 opcionales omitidas. Las 13 integraciones reales de Podman pasaron en un job separado. Son resultados de ese código. [Suite ordinaria](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48333531571/job/148408201709) · [Podman rootless](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48333531571/job/148408202108)
- Las demos emplean datos sintéticos. Los [experimentos multicaso](docs/historial.md#experimento-multicaso-del-15-de-octubre) y los [recorridos de producto](docs/cierre-v1.md#recorridos-de-producto) documentan ejecuciones concretas y sus límites. Los registros locales de `runs/` quedan fuera de Git.

## Versiones y documentación

[v1.6.0](docs/notas-v1.6.0.md) permite preparar una revisión entre ramas antes de abrir una PR. Para consultar las etapas anteriores, están las notas de [v1.5.0](docs/notas-v1.5.0.md), [v1.4.0](docs/notas-v1.4.0.md), [v1.3.0](docs/notas-v1.3.0.md), [v1.2.0](docs/notas-v1.2.0.md), la [preparación de tareas de v1.1](docs/preparacion-tareas.md) y el [cierre de v1](docs/cierre-v1.md). También puedes consultar [inspección y exportación](docs/inspector-proyectos.md), [historial de experimentos](docs/historial.md) y [releases publicadas](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases).
