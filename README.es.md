# Code Review Orchestrator

[English](README.md) · **Español**

Code Review Orchestrator te ayuda a decidir si incorporas un cambio propuesto por un agente. Puedes evaluar una tarea de Python con pruebas independientes, revisar un diff sin ejecutar el código o comparar los hallazgos de revisiones guardadas sin conexión. Tú delimitas el alcance y decides qué incorporar.

## Inicio rápido sin credenciales

Ejecuta los ejemplos desde la raíz de esta copia con **Python 3.12**. No necesitan instalar el paquete, llamar a modelos ni ejecutar Podman. La CLI muestra los resultados en español.

| Si quieres… | Empieza por | Necesitas además |
|---|---|---|
| Revisar un cambio antes de compartir código | [Ver exclusiones, guardar la vista y leer las fuentes](docs/revision-diff.md#primera-revisión-el-refactor-de-booking_batch) | Git, los commits del cambio, Bash y `mktemp` para el ejemplo |
| Interpretar una ejecución guardada | [Distinguir la consulta del resultado](#demo-sin-modelo) | Basta una extracción de archivos |
| Comparar dos revisiones | [Probar la demo de selección](#comparar-dos-revisiones) | Git, sin necesidad de historial previo |

**¿Usas v2.0.0?** Sigue la [guía de ese tag](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/v2.0.0/docs/revision-diff.md). En el listado siguiente sustituye `--explain-exclusions` por `--reviewable-only`. Reabre sin `--format` para leer el JSON. Las explicaciones de exclusiones y la vista en texto son posteriores. [Versiones publicadas](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases)

### Revisar un cambio local

Si aún no tienes el repositorio, puedes descargar el historial público con Git. Este paso necesita red y crea un directorio nuevo. Continúa con el README de la copia que obtengas.

```bash
git clone https://github.com/alvaro-salvador-huertas/code-review-orchestrator.git
cd code-review-orchestrator
```

En un clon con ambos commits de la PR #25, consulta el alcance sin conexión. Los nombres de archivo pueden ser privados.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . \
  --base 8e6415f117d1056f560801574297890d5ead9e17 \
  --candidate 9318c5b02c20daa7362194f40a2e4c2ee36ce38d \
  --list-files --explain-exclusions
```

Busca `booking_batch.py` en `elegibles_por_metadatos` (`archivos` en el listado filtrado de v2.0.0). Pasa el [filtro de metadatos](docs/revision-diff.md#entender-qué-rutas-quedan-fuera).

**Con las nuevas opciones de esta copia**, [guarda la vista](docs/revision-diff.md#leer-los-materiales-antes-de-autorizar-una-revisión) con `--save-preview`. Reábrela con `--from-preview VISTA --format text` antes de compartir nada. Revisa las versiones completas además del parche. [Cuándo detenerse](docs/revision-diff.md#cuándo-detenerse) muestra por qué puede faltar información incluso si eliges todas las rutas elegibles.

### Comparar dos revisiones

La [demo de selección](examples/compare_review_runs/demo.py) crea un repositorio temporal y dos informes sintéticos. Funciona incluso desde una extracción sin `.git`.

```bash
python3 -B examples/compare_review_runs/demo.py --seleccion
```

El inventario ordena las carpetas por nombre y muestra `later` antes de `older`. La demo elige `older` como `anterior` y `later` como `posterior`. Al reabrir el plan, comprueba las huellas e imprime un resumen en Markdown. Busca este fragmento.

```text
## Hallazgos nuevos

- `src/informe final.py`:1 (candidato) · `El subtotal siempre empieza en cero.`
```

Ambas revisiones cubrieron el mismo archivo. La anterior registró cero hallazgos. Solo la posterior señaló el subtotal en la línea 1 del candidato. Es una observación simulada. La demo no ejecuta ninguna prueba sobre el cálculo.

## Demo sin modelo

El inspector lee un [registro sintético incluido en el clon](examples/inspect_run/README.md) con la biblioteca estándar de Python.

```bash
python3 -B -m code_review_orchestrator inspect-run --run examples/inspect_run/aprobada --format json
```

El comando termina con código **0**. En el JSON, `consulta.estado` vale `completada` porque el inspector terminó de leer el registro. `ejecucion.estado` vale `aprobada` porque ese fue el resultado archivado.

```bash
python3 -B -m code_review_orchestrator inspect-run --run examples/inspect_run/fallo_agente --format json
```

La consulta también termina con **0**. El registro indica `fallo_agente` y `ejecucion.codigo_salida` vale **3**. El inspector pudo leer la ejecución fallida.

## CLI unificada

Ejecuta `python3 -B -m code_review_orchestrator --help` para ver los comandos. Añade `--help` al subcomando que quieras consultar.

## Guarda tu propia pareja

Ejecuta este bloque en una misma sesión de Bash desde la raíz de esta copia. Con `mktemp` crearás un directorio de trabajo nuevo. La demo escribe su salida en `$work/demo.log` y crea `inventario.json` y `pareja.json` en `$demo`. Tú crearás un inventario y un plan aparte. Si falla algún paso, detente.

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

El último comando lee `$work/pair.json`. En su Markdown debería aparecer el mismo hallazgo del subtotal. Las dos rutas relativas que recibe `select` se resuelven desde la carpeta que contiene `inventory.json`.

**Buscar por commit.** En la misma terminal, busca el candidato posterior por su SHA completo en minúsculas. Deberías obtener un registro de `later`.

```bash
python3 -B -m code_review_orchestrator inventory \
  --root "$demo/revisiones guardadas" \
  --candidate 38e7e6046d89335c2f1cc3b12770725b6ef1c21e --format json
```

Usa `--candidate` **en lugar de** `--inventory`. Solo `--inventory` admite los filtros por ruta exacta en la selección archivada (`--selected-path`) y por estado del informe (`--status`). Usa `--inventory --format json` para generar la entrada de `select`.

**Con tus propios informes.** Apunta `--root` a la colección y redirige el inventario a un archivo nuevo. Cada fila representa una ubicación, incluidas las copias. Dos revisiones del mismo candidato pueden cubrir archivos distintos. Elige dos valores diferentes de `registros[].directorio` con `estado` igual a `informe_disponible`. Indica con `--guardar` un nombre libre en una carpeta existente fuera de ambos informes. Si el archivo ya existe, `select` devuelve **2** y lo conserva. Para buscar y seleccionar basta con Python y los registros.

### Reabrir un plan de v1.7.0

¿Ya tienes un plan? Desde la raíz de esta copia, asigna a `plan` la ruta del plan JSON guardado y a `repo` la del repositorio que contiene los commits revisados. Conserva esos objetos Git para comprobar la cobertura entre commits. Si prefieres practicar con la pareja nueva, usa `plan="$work/pair.json"` y `repo="$demo/repo.git"` en la misma sesión de Bash.

```bash
python3 -B -m code_review_orchestrator compare \
  --seleccion "$plan" --repo "$repo" --format markdown
```

Con v2.0.0 pudimos reabrir el plan de la demo de selección de v1.7.0 conservando los informes originales en su sitio. Puedes mover el plan porque guarda las rutas absolutas de los informes. También registra los roles y las huellas SHA-256 de los artefactos leídos al elegir la pareja.

Si mueves un informe, [genera otro inventario y vuelve a elegir](docs/comparar-revisiones.md#guardar-una-pareja-del-inventario-y-repetir-la-comparación). Si falta una ubicación o cambia una huella, recibirás el código **2**, un diagnóstico en stderr y stdout vacío. Las huellas detectan cambios desde la selección. Acreditar la autoría requiere pruebas independientes.

## Uso desde la raíz del proyecto

<a id="roles-y-decisiones"></a>
<a id="planificación-y-llamadas-a-modelos"></a>
<a id="preparar-una-tarea-desde-un-plan-sin-modelo"></a>

- **Planificar una tarea.** Usar `plan` con una petición nueva puede invocar a Codex. Revisa el alcance, las preguntas y los criterios de aceptación propuestos. Puedes [preparar una tarea](docs/preparacion-tareas.md) en local a partir de un [plan guardado](docs/planificacion-proyectos.md).
- **Evaluar cambios en Python.** Tú defines la [tarea y las pruebas](docs/tareas-configurables.md). El agente desarrollador trabaja sobre una copia, un evaluador independiente ejecuta las pruebas y el revisor examina el cambio y los resultados registrados. El [controlador](docs/orquestacion-proyectos.md) limita los intentos y conserva las evidencias. [Flujo y presupuestos](docs/funcionamiento.md)
- **Revisar un diff.** Elige dos commits, de uno a tres archivos de Python, Java o C++ y criterios explícitos. Inspecciona la vista previa antes de autorizar al revisor a leer las fuentes y el parche. La [revisión estática](docs/revision-diff.md) archiva los hallazgos y sus ubicaciones sin ejecutar el candidato.
- **Seguir un hallazgo.** [Compara informes guardados](docs/comparar-revisiones.md) directamente o mediante un plan. Puedes [resolver dudas de correspondencia](docs/comparar-revisiones.md#resolver-parejas-indeterminadas) con una justificación para la pareja ordenada. El [historial](docs/comparar-revisiones.md#seguir-un-historial-de-tres-o-más-revisiones) enlaza coincidencias confirmadas entre revisiones consecutivas y deja visibles los huecos de cobertura.

<a id="cómo-funciona"></a>

## Requisitos por flujo de trabajo

<a id="preparar-el-evaluador-aislado"></a>

- **Pruebas aisladas de Python.** Necesitas Linux, Podman rootless, rangos subordinados de UID/GID, cgroups v2 con delegación y una imagen fijada por digest. Prepara la imagen antes de evaluar. El evaluador comprueba los controles antes de ejecutar las pruebas sin red. El aislamiento cubre los [recorridos documentados del evaluador](docs/aislamiento-evaluador-python.md).

<a id="revisar-una-pr-de-github"></a>
<a id="revisar-un-diff-local-sin-modelo"></a>

- **Vistas previas de diffs locales.** Usan Git. Consultar los metadatos de una PR requiere además conexión y `gh` con acceso de lectura. Para llamar a modelos necesitas autenticarte en Codex CLI y tener acceso al servicio. En una revisión estática, `--invoke-model` autoriza la llamada y `--output` indica un directorio nuevo. [Entornos y credenciales](docs/credenciales-y-entornos.md)

## Evidencia y límites

<a id="resultados-reales-y-simulados"></a>
<a id="intervención-humana-y-límites"></a>
<a id="ampliación-a-ambos-casos-15-de-octubre-de-2026"></a>

- **Búsqueda.** El código **0** indica una consulta completa para los registros reconocibles, incluso sin coincidencias. **1** indica resultados parciales. Comprueba `incidencias` y, en el inventario, `sin_clasificar`. Puedes elegir dos informes disponibles y verificados de un inventario parcial. El plan conserva ese estado.
- **Interpretación.** Cero hallazgos es un recuento conocido. En un intento interrumpido se desconoce el recuento (`hallazgos: null`). Si faltan los materiales archivados, también se desconoce la selección de archivos (`archivos: null`). Si un hallazgo deja de aparecer, comprueba el comportamiento antes de dar el defecto por corregido.
- **Comparación.** El último comando `compare` de la demo devuelve **0** por defecto. Con [`--ci`](docs/comparar-revisiones.md#usar-el-resultado-en-ci), un hallazgo solo posterior en un alcance comparable produce **1**. La incertidumbre o una diferencia de alcance tienen prioridad y producen **2** con la comparación en stdout.

[Selección de alcance](evals/review_scope/README.md) permite recalcular métricas sobre predicciones sintéticas. El experimento no elige archivos para la CLI. El [estudio de rendimiento](docs/engineering/test-suite-performance/README.md) explica por qué las diferencias de comportamiento pesaron más que el ahorro local y la suite sigue en serie. Ambos estudios están en inglés.

Para el árbol de v2.0.0, consulta las [pruebas ordinarias del push a main](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48995400849/job/150699269712) y las [integraciones de Podman rootless de la PR #79](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48993985300/job/150694747916). La PR probó un merge sintético con el mismo árbol.

## Versiones y documentación

[Alcance y vistas previas en v2.1.0](docs/notas-v2.1.0.md) · [Migración a v2.0.0](docs/notas-v2.0.0.md)

**¿Vienes de v1.7.0?** v2.0.0 retira once scripts de la raíz del repositorio. Sus módulos de Python dejan de estar disponibles con los nombres de nivel superior. Consulta la [tabla de comandos e importaciones](CONTRIBUTING.md#migrating-root-scripts) para actualizar tus automatizaciones. Si ya tienes un plan de comparación, puedes [reabrir la pareja guardada](#reabrir-un-plan-de-v170).

[Resúmenes de proyectos y exportación a CSV](docs/inspector-proyectos.md) · [Experimentos anteriores](docs/historial.md#experimento-multicaso-del-15-de-octubre) · [Recorridos de producto](docs/cierre-v1.md#recorridos-de-producto) · [Versiones publicadas](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases)

Las notas históricas reflejan el estado de publicación y los comandos de su época. [v1.7.0](docs/notas-v1.7.0.md) introdujo la demo de selección. También puedes consultar las notas de [v1.6.0](docs/notas-v1.6.0.md), [v1.5.0](docs/notas-v1.5.0.md), [v1.4.0](docs/notas-v1.4.0.md), [v1.3.0](docs/notas-v1.3.0.md) y [v1.2.0](docs/notas-v1.2.0.md).

## Licencia

Este proyecto se distribuye bajo la [licencia MIT](LICENSE).
