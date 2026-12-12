# Code Review Orchestrator

[English](README.md) · **Español**

Code Review Orchestrator te ayuda a decidir si incorporas un cambio propuesto por un agente. Puedes evaluar una tarea de Python con pruebas independientes, revisar un diff sin ejecutar el código o comparar los hallazgos de revisiones guardadas sin conexión. Tú delimitas el alcance y decides qué incorporar.

**Última versión estable** · [v2.0.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases/tag/v2.0.0) · [Notas de migración](docs/notas-v2.0.0.md)

**¿Vienes de v1.7.0?** v2.0.0 retira once scripts de la raíz del repositorio. Sus módulos de Python dejan de estar disponibles con los nombres de nivel superior. Consulta la [tabla de comandos e importaciones](CONTRIBUTING.md#migrating-root-scripts) para actualizar tus automatizaciones. Si ya tienes un plan de comparación, puedes [reabrir la pareja guardada](#reabrir-un-plan-de-v170).

## Inicio rápido sin credenciales

Prueba la [demo de selección](examples/compare_review_runs/demo.py) con **Python 3.12** (`python3`) y **Git**. Empieza en un directorio vacío. Necesitas conexión para clonar el repositorio público en el tag indicado. Una vez dentro del clon, puedes ejecutar los ejemplos sin conexión ni credenciales. No hace falta instalar el paquete, llamar a modelos ni usar Podman.

**Mantén abierta esta página.** Los README incluidos en el tag aún muestran comandos de v1.7.0. Tras la clonación, sigue los pasos de esta página. El aviso de Git sobre `detached HEAD` es normal al elegir un tag.

```bash
git clone --branch v2.0.0 https://github.com/alvaro-salvador-huertas/code-review-orchestrator.git
cd code-review-orchestrator
python3 -B examples/compare_review_runs/demo.py --seleccion
```

La demo crea un repositorio Git temporal y dos revisiones sintéticas. El inventario se ordena por directorio, de ahí que `later` aparezca antes que `older`. El listado no establece la cronología. Tú asignas los roles de la comparación.

La demo guarda `older` como `anterior` y `later` como `posterior`. Al reabrir el plan, comprueba los informes con las huellas guardadas e imprime un resumen en Markdown. Busca este fragmento.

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

## CLI unificada

Ejecuta `python3 -B -m code_review_orchestrator --help` para ver los comandos. Pasa los argumentos originales después del nuevo subcomando, como en el ejemplo de `inspect-run`.

## Guarda tu propia pareja

Ejecuta este bloque en una misma sesión de Bash desde la raíz de v2.0.0. Con `mktemp` crearás un directorio de trabajo nuevo. La demo escribe su salida en `$work/demo.log` y crea `inventario.json` y `pareja.json` en `$demo`. Tú crearás un inventario y un plan aparte. Si falla algún paso, detente.

```bash
work=$(mktemp -d)
demo="$work/revisión local"
python3 -B examples/compare_review_runs/demo.py --seleccion --output "$demo" > "$work/demo.log"

python3 -B -m code_review_orchestrator inventory \
  --root "$demo/revisiones guardadas" \
  --inventory --selected-path 'src/informe final.py' \
  --status informe_disponible --format json > "$demo/inventory.json"

python3 -B -m code_review_orchestrator select \
  --inventario "$demo/inventory.json" \
  --anterior 'revisiones guardadas/older' \
  --posterior 'revisiones guardadas/later' \
  --guardar "$work/pair.json"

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

¿Ya tienes un plan? Desde la raíz de v2.0.0, asigna a `plan` la ruta del plan JSON guardado y a `repo` la del repositorio que contiene los commits revisados. Conserva esos objetos Git para comprobar la cobertura entre commits. Si prefieres practicar con la pareja nueva, usa `plan="$work/pair.json"` y `repo="$demo/repo.git"` en la misma sesión de Bash.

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

- **Planificar una tarea.** Revisa el alcance, las preguntas y los criterios de aceptación propuestos. Puedes [preparar una tarea](docs/preparacion-tareas.md) en local a partir de un [plan guardado](docs/planificacion-proyectos.md).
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

Para el árbol de v2.0.0, consulta las [pruebas ordinarias del push a main](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48995400849/job/150699269712) y las [integraciones de Podman rootless de la PR #79](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48993985300/job/150694747916). La PR probó un merge sintético con el mismo árbol.

## Versiones y documentación

[Resúmenes de proyectos y exportación a CSV](docs/inspector-proyectos.md) · [Experimentos anteriores](docs/historial.md#experimento-multicaso-del-15-de-octubre) · [Recorridos de producto](docs/cierre-v1.md#recorridos-de-producto) · [Versiones publicadas](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases)

Las notas históricas reflejan el estado de publicación y los comandos de su época. [v1.7.0](docs/notas-v1.7.0.md) introdujo la demo de selección. También puedes consultar las notas de [v1.6.0](docs/notas-v1.6.0.md), [v1.5.0](docs/notas-v1.5.0.md), [v1.4.0](docs/notas-v1.4.0.md), [v1.3.0](docs/notas-v1.3.0.md) y [v1.2.0](docs/notas-v1.2.0.md).
