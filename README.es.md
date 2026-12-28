# Code Review Orchestrator

**Comprueba qué código recibiría la IA y qué archivos se quedarían fuera.**

[English](README.md) · [Ubuntu](#escritorio-opcional-en-ubuntu) · [Demo](#prueba-la-demo) · [Tu repositorio](#revisa-tu-último-commit) · [Guías](#uso-desde-la-raíz-del-proyecto)

### Escritorio opcional en Ubuntu

[Descargas de Ubuntu](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases) · [Construir el paquete](packaging/README.md)

**[Ver la demo de escritorio · 38 segundos](https://alvarosalvadorhuertas.com/code-review-orchestrator/#demo)**

Preparo una revisión con un repositorio de prueba y después abro un informe simulado de la demo integrada.

[![Ver el vídeo de CRO Desktop. El parche de pricing.py muestra cómo cambia el total de un pedido.](https://alvarosalvadorhuertas.com/assets/projects/cro-desktop-demo-v2.3.0.webp)](https://alvarosalvadorhuertas.com/code-review-orchestrator/#demo)

En **Ubuntu 24.04 amd64**, busca el archivo `.deb` de CRO Desktop en los adjuntos de la versión. Los ZIP y tar.gz automáticos solo contienen las fuentes. Abre el paquete con el instalador del sistema y pulsa **Super** para buscar **Code Review Orchestrator**. El instalador puede necesitar conexión y permisos para resolver dependencias.

Pulsa **Probar demo** y después **Ver informe de ejemplo**. Haz clic en la línea del hallazgo para comprobar la cita en el archivo. La demo es sintética y funciona sin cuenta. [Ver la captura del informe simulado](docs/images/desktop-demo.png).

- **Inspeccionar.** Pulsa **Elegir repositorio** y elige su raíz. Se compara el último commit con su primer padre. Quedan fuera las ediciones sin commit. Comprueba las exclusiones, marca de uno a tres archivos, escribe tu pregunta y pulsa **Preparar vista**. Puedes leer el parche, las dos versiones y los materiales antes de decidir.
- **Guardar.** El JSON privado contiene fuentes completas. Para reabrirlo en modo lectura elige **Abrir vista**, el JSON y la raíz que conserva ambos commits. Si quieres revisar de nuevo, prepara otra vista y comprueba los identificadores.
- **Revisar con IA** es opcional. Requiere [Codex CLI](https://developers.openai.com/codex/cli/) instalado y autenticado aparte. Solo **Autorizar y enviar una vez** permite compartir versiones completas seleccionadas, parche, criterio, instrucciones y esquema con el proveedor configurado. Puede consumir cuota. Se crea un registro privado. CRO no ejecuta el proyecto ni sus pruebas. Tú decides si la evidencia basta.

#### Para probar desde esta rama candidata

El instalador publicado de **v2.3.0** y el vídeo muestran la experiencia anterior. Para probar estos cambios, ejecuta la interfaz desde las fuentes de esta rama como se indica más abajo.

- **Dos demos sin cuenta.** Usa **Probar demo** para ver el subtotal o **Demo de 3 archivos** para seguir un descuento desde la caja hasta la regla de envío y sus pruebas. Abre **Ver informe de ejemplo** y pulsa la línea citada. El informe está escrito de antemano y CRO verifica la cita. Ninguna demo usa IA, envía datos ni ejecuta las pruebas.
- **Cambiar de carpeta.** Si cancelas o falla la apertura, sigues en la revisión anterior. Si elegiste un JSON, puedes volver a intentar la apertura con otra carpeta. Editar la pregunta o la selección sí invalida la vista preparada. **Inicio** cancela la apertura pendiente. Si después decides conservar tu revisión, el otro proyecto queda cerrado.
- **Comprobar Git** actualiza el aviso sin cambiar los commits fijados. Las ediciones, el índice y los archivos nuevos quedan fuera. La comprobación omite los submódulos. Si CRO no puede comprobarlos de forma segura, muestra «Estado desconocido». **Actualizar comparación** carga el último commit y su primer padre. Al cambiar los commits conserva la pregunta y las rutas aún elegibles. Prepara otra vista y comprueba los SHA antes de autorizar. Una vista guardada sigue siendo de solo lectura.
- **Autorización de revisión.** Si cambia el estado de Git que muestra el diálogo, ese intento queda anulado. Vuelve a la vista y solicita otra revisión. Comprueba los dos identificadores y el aviso antes de autorizar la selección fijada.
- **Preguntas pegadas.** Cada pulsación de **Localizar** selecciona el siguiente carácter incompatible y muestra su posición y código Unicode. CRO trata la marca inicial de UTF-8 como parte de la pregunta si el portapapeles aún la conserva. Si el texto es ambiguo o no se puede descodificar, la pregunta se mantiene intacta. Si aparece **Revisar corrección**, compara la propuesta y decide si quieres aplicarla. Puedes deshacer con Ctrl+Z. Edita a mano las marcas de dirección y otros caracteres sensibles.

Para desinstalar, retira **cro-desktop** con el gestor de aplicaciones. Los proyectos, vistas e informes de tu carpeta personal se conservan.

<details>
<summary>Desde las fuentes y acceso de usuario opcional</summary>

La CLI funciona sin Qt. Para la interfaz desde un clon necesitas Python 3.12, Git y una sesión gráfica con las bibliotecas de Qt para X11, incluida `libxcb-cursor0`. La entrada de usuario tiene prioridad sobre la del sistema. Elige un solo método. Cierra la ventana para continuar con la instalación de usuario.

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

Conserva el entorno en su ubicación. Para retirar la copia instalada y la entrada del menú, ejecuta `python3 "$data/cro-desktop/$sha/tools/install_desktop.py" remove` con los valores de la instalación. Se conservan el entorno, los proyectos y las vistas.

</details>

## Desde la terminal

Descarga o clona **esta revisión** y abre la carpeta de `cro`. Basta con Python 3.12 y Git. Ambas órdenes funcionan sin conexión ni credenciales.

<a id="inicio-rápido-sin-credenciales"></a>

### Prueba la demo

```bash
./cro demo
```

En el ejemplo sintético, el subtotal pasa de 1 a 0. Si falta el permiso de ejecución, usa `python3 cro demo`. [v2.1.0](docs/notas-v2.1.0.md) aún no incluía el lanzador.

<details>
<summary>Ver el extracto del parche</summary>

```text
  | -subtotal = 1
  | +subtotal = 0
```

Usa `./cro demo --full` para leer ambas versiones, las instrucciones y el esquema de respuesta. Nada queda guardado.

</details>

<a id="revisa-un-cambio-en-tu-propio-repositorio"></a>

### Revisa tu último commit

**La vista puede mostrar rutas y archivos privados completos.** Ninguna orden envía código, ejecuta el candidato ni llama a un modelo.

```bash
./cro preview "../mi proyecto"
```

Sustituye la ruta por la raíz de tu copia de trabajo Git. CRO compara el último commit con su primer padre y deja fuera los cambios sin confirmar. Necesitas ambos commits en local.

1. Comprueba las exclusiones. Elige de uno a tres archivos elegibles por número. Si no hay ninguno, detente.
2. Escribe una pregunta. CRO valida el contenido y muestra un extracto. Pulsa **d** para leer el detalle, **g** para guardar un JSON privado o **s** para salir. Guardar no autoriza el envío.

## ¿Qué puedes comprobar con un solo archivo?

En la [PR #85](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/85) solo uno de los cinco archivos modificados era elegible. Elige una pregunta antes de desplegar la respuesta.

![Cinco archivos modificados. Solo pasa plan_pr_review.py. Tres superan los 24 KiB y uno tiene una extensión no admitida.](docs/images/scope-pr85-es.svg)

<details>
<summary><strong>¿Puedo revisar cómo se muestran las exclusiones?</strong></summary>

Sí, si acotas la revisión a la presentación. [El inspector](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/bd19da268e10f4b8ed9d4d4e80bef305a6ae06b3/code_review_orchestrator/planning/plan_pr_review.py#L167-L190) permite comprobar cómo distingue el informe las rutas excluidas de las elegibles sin seleccionar.

</details>

<details>
<summary><strong>¿Puedo verificar si cada exclusión es correcta?</strong></summary>

Detente aquí. [El clasificador](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/bd19da268e10f4b8ed9d4d4e80bef305a6ae06b3/code_review_orchestrator/diff_review/review_diff.py#L355-L446) y dos archivos de pruebas superan el límite de tamaño. Consulta esa lógica por separado o limita la pregunta a la presentación.

</details>

El filtro decide la elegibilidad por metadatos. Incluso una vista validada con todos los archivos elegibles puede dejar fuera la evidencia que necesitas.

## Uso desde la raíz del proyecto

[Leer un registro solo con Python](#demo-sin-modelo) · [Comparar dos informes simulados](#prueba-un-cambio-de-una-línea) · [Inspeccionar Booking](#revisar-un-cambio-local) · [Migración](#versiones-y-documentación) · [Investigación](#evidencia-y-límites) · [MIT](LICENSE)

**Vista guiada.** Si rediriges la entrada o la salida, solo verás el inventario. Añade `--all` para ver todas las rutas o pulsa **v** al elegir en la terminal. Solo **g** guarda la vista en un directorio privado nuevo dentro de tu carpeta personal. Conserva el JSON original y ambos commits. La orden que aparece permite reabrirlo desde la raíz de CRO. En una fusión, el primer padre suele corresponder a la rama que recibió el cambio. El commit inicial no tiene padre y un clon superficial puede omitirlo.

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

- **Vistas previas de diffs locales.** Usan Git. El límite es de 24 KiB por versión y 160 KiB para los materiales combinados. Consultar los metadatos de una PR requiere además conexión y `gh` con acceso de lectura. Para llamar a modelos necesitas autenticarte en Codex CLI y tener acceso al servicio. En una revisión estática, `--invoke-model` autoriza la llamada y `--output` indica un directorio nuevo. [Entornos y credenciales](docs/credenciales-y-entornos.md)

## Demo sin modelo

Desde la raíz del ZIP extraído o del clon, lee un [registro sintético incluido](examples/inspect_run/README.md). Basta Python 3.12 y su biblioteca estándar.

```bash
python3 -B -m code_review_orchestrator inspect-run \
  --run examples/inspect_run/aprobada --format json
```

El comando termina con código **0**. En el JSON, `consulta.estado` vale `completada` porque el inspector terminó de leer el registro. `ejecucion.estado` vale `aprobada` porque ese fue el resultado archivado.

```bash
python3 -B -m code_review_orchestrator inspect-run \
  --run examples/inspect_run/fallo_agente --format json
```

La consulta también termina con **0**. El registro indica `fallo_agente` y `ejecucion.codigo_salida` vale **3**. El inspector pudo leer la ejecución fallida.

## CLI unificada

Ejecuta `python3 -B -m code_review_orchestrator --help` para ver los comandos. Añade `--help` al subcomando que quieras consultar.

## Revisar un cambio local

**Booking, PR #25.** Para este ejemplo histórico necesitas un clon con ambos commits. El ZIP por sí solo no los contiene. Desde la raíz de ese clon, comprueba el inventario.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . \
  --base 8e6415f117d1056f560801574297890d5ead9e17 \
  --candidate 9318c5b02c20daa7362194f40a2e4c2ee36ce38d \
  --list-files --explain-exclusions
```

Busca `booking_batch.py` en `elegibles_por_metadatos`. [Guarda la vista de Booking](docs/revision-diff.md#primera-revisión-el-refactor-de-booking_batch) y consulta [cuándo detenerse en la PR #85](docs/revision-diff.md#cuándo-detenerse). Solo una de sus cinco rutas pasa el filtro y falta el módulo que clasifica las exclusiones.

**¿Usas v2.0.0?** En el bloque de Booking sustituye `--explain-exclusions` por `--reviewable-only` y busca `archivos`. Reabre sin `--format` para leer el JSON. Las explicaciones de exclusiones y la vista en texto llegaron después. [Guía de v2.0.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/v2.0.0/docs/revision-diff.md)

<details>
<summary>Resolver los commits y preparar un cambio de precio con la CLI avanzada</summary>

En Bash, quédate en la raíz de Code Review Orchestrator y sustituye la ruta de `repo` por la de tu proyecto. Necesitas Python 3.12 y Git. Incluso los nombres de archivo pueden ser privados.

Git obtiene los SHA completos del último commit y de su primer padre. En una fusión, el primer padre suele ser la punta de la rama que recibió el cambio. Los cambios sin confirmar quedan fuera.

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

Si falla el listado, detente. Si Git no encuentra el padre, comprueba el historial. Un commit inicial carece de padre y un clon superficial puede omitirlo. Usa una copia con ambos commits. El listado admite ramas locales y SHA completos. Resuelve expresiones como `HEAD~1` con Git antes de pasárselas.

**¿Basta con los archivos elegibles?** Imagina que `precio.py` pasa de 10 a 12 y `notas.md` contiene la tarifa acordada. El filtro excluye la nota por extensión. Si la tarifa era 12, el cambio es correcto. Si era 19, es incorrecto. Seleccionar solo `precio.py` mostraría el mismo código en ambos casos.

Para verificar la tarifa, detente y consulta la nota. Si solo quieres comprobar el cambio de precio, adapta el archivo y el criterio a tu inventario. Sigue en la misma sesión y mantén privada la carpeta que crea `mktemp`. La terminal mostrará el parche y las versiones completas, incluidas las líneas sin cambios.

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

Conserva el JSON de `--save-preview` y los objetos Git de ambas versiones. Redirigir la salida de pantalla puede perder la procedencia. La vista no autoriza el envío. [Requisitos para invocar al revisor](#requisitos-por-flujo-de-trabajo)

</details>

<a id="comparar-dos-revisiones"></a>

<a id="prueba-un-cambio-de-una-línea"></a>

## Compara dos informes simulados

Este ejemplo independiente conserva el repositorio Git, los informes y el plan. A diferencia de `./cro demo`, compara dos **informes** sobre una base común. El hallazgo es sintético.

En la raíz del [ZIP de v2.1.0 extraído](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/archive/refs/tags/v2.1.0.zip) o del clon, usa Bash, Python 3.12, Git y `mktemp`. Si usas el ZIP, sigue esta página. La guía incluida es anterior.

La [demo](examples/compare_review_runs/demo.py) crea un repositorio y dos informes sintéticos en una carpeta temporal nueva. No requiere red, credenciales ni modelos. No tienes que instalar el paquete. Anota la ruta que muestra `work` y conserva la sesión. Si algo falla, detente.

```bash
work=$(mktemp -d) &&
printf 'work=%s\n' "$work" &&
src=examples/compare_review_runs &&
python3 -B "$src/demo.py" \
  --seleccion --output "$work/demo"
```

Busca **Hallazgos nuevos**. La demo guarda y reabre un plan de comparación. El informe anterior (`older`) no registró hallazgos. El posterior (`later`) dice «El subtotal siempre empieza en cero». Es una observación simulada. ¿Qué cambió en el código?

<details>
<summary>Inspeccionar input-2 e input-3 a mano y recuperar los materiales guardados</summary>

### Comprueba el alcance

Ambos informes comparaban su candidato con la misma base (`input-1`). Ahora compara **directamente** los dos candidatos, `input-2` e `input-3`.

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

Hay una ruta modificada, `src/informe final.py`, y ninguna excluida. Figura en `elegibles_por_metadatos` porque pasa el [filtro de metadatos](docs/revision-diff.md#entender-qué-rutas-quedan-fuera). `sin_propuesta` indica que el listado no consultó ninguna selección. Aún no se ha validado el contenido.

### Lee lo que compartirías

Selecciona el archivo con `--file` y fija un criterio con `--criterion`. `--save-preview` valida los materiales y guarda la vista sin imprimirla. La segunda orden abre el JSON en texto. **La vista puede contener información privada**, incluidas líneas que no han cambiado.

Busca `Parche` en la terminal. Verás `-subtotal = 1` y `+subtotal = 0`. Después, en `Versiones completas`, lee ambas versiones del archivo. [Navegación opcional con `less`](docs/revision-diff.md#navegar-por-vistas-largas-con-less)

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

**Detente aquí.** «Vista previa validada localmente · sin dictamen» confirma la validez de los materiales. La inspección no ejecuta el candidato ni las pruebas. Tú decides si hay evidencia suficiente para solicitar una revisión aparte. [Cómo volver a abrir la comparación y la vista](#recupera-la-demo).

### Recupera la demo

La carpeta temporal puede desaparecer al limpiar el sistema. Conserva el JSON de la vista, el repositorio y los informes en su ubicación original. El plan guarda rutas absolutas. Si cambias de terminal, vuelve a la raíz del controlador y asigna a `work` la ruta que anotaste.

```bash
python3 -B -m code_review_orchestrator compare \
  --seleccion "$work/demo/pareja.json" \
  --repo "$work/demo/repo.git" --format markdown &&
python3 -B -m code_review_orchestrator review-diff \
  --repo "$work/demo/repo.git" \
  --from-preview "$work/view.json" --format text
```

La primera orden comprueba las huellas de los informes y recupera la comparación. La segunda vuelve a validar la vista con el repositorio de la demo.

</details>

## Guarda tu propia pareja

Ejecuta primero la [demo de dos informes](#prueba-un-cambio-de-una-línea) y conserva `work`. El inventario original (`inventario.json`) ordena `later` antes de `older` por nombre. Elige `older` como anterior y `later` como posterior. Este bloque crea otro inventario y otro plan una sola vez por carpeta.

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

Si el bloque se detiene sin mostrar nada, comprueba `work` o genera una demo nueva. El último comando lee `$work/pair.json`. En su Markdown debería aparecer el mismo hallazgo del subtotal. Las dos rutas relativas que recibe `select` se resuelven desde la carpeta que contiene `inventory.json`.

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

## Evidencia y límites

<a id="resultados-reales-y-simulados"></a>
<a id="intervención-humana-y-límites"></a>
<a id="ampliación-a-ambos-casos-15-de-octubre-de-2026"></a>

- **Búsqueda.** El código **0** indica una consulta completa para los registros reconocibles, incluso sin coincidencias. **1** indica resultados parciales. Comprueba `incidencias` y, en el inventario, `sin_clasificar`. Puedes elegir dos informes disponibles y verificados de un inventario parcial. El plan conserva ese estado.
- **Interpretación.** Cero hallazgos es un recuento conocido. En un intento interrumpido se desconoce el recuento (`hallazgos: null`). Si faltan los materiales archivados, también se desconoce la selección de archivos (`archivos: null`). Si un hallazgo deja de aparecer, comprueba el comportamiento antes de dar el defecto por corregido.
- **Comparación.** El último comando `compare` de la demo de dos informes devuelve **0** por defecto. Con [`--ci`](docs/comparar-revisiones.md#usar-el-resultado-en-ci), un hallazgo solo posterior en un alcance comparable produce **1**. La incertidumbre o una diferencia de alcance tienen prioridad y producen **2** con la comparación en stdout.

[Selección de alcance](evals/review_scope/README.md) permite recalcular métricas sobre predicciones sintéticas. El experimento no elige archivos para la CLI. El [estudio de rendimiento](docs/engineering/test-suite-performance/README.md) explica por qué las diferencias de comportamiento pesaron más que el ahorro local y la suite sigue en serie. Ambos estudios están en inglés.

Para el árbol de v2.0.0, consulta las [pruebas ordinarias del push a main](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48995400849/job/150699269712) y las [integraciones de Podman rootless de la PR #79](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/48993985300/job/150694747916). La PR probó un merge sintético con el mismo árbol.

## Versiones y documentación

[Alcance y vistas previas en v2.1.0](docs/notas-v2.1.0.md) · [Migración a v2.0.0](docs/notas-v2.0.0.md)

**¿Vienes de v1.7.0?** v2.0.0 retira once scripts de la raíz del repositorio. Sus módulos de Python dejan de estar disponibles con los nombres de nivel superior. Consulta la [tabla de comandos e importaciones](CONTRIBUTING.md#migrating-root-scripts) para actualizar tus automatizaciones. Si ya tienes un plan de comparación, puedes [reabrir la pareja guardada](#reabrir-un-plan-de-v170).

[Resúmenes de proyectos y exportación a CSV](docs/inspector-proyectos.md) · [Experimentos anteriores](docs/historial.md#experimento-multicaso-del-15-de-octubre) · [Recorridos de producto](docs/cierre-v1.md#recorridos-de-producto) · [Versiones publicadas](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases)

Las notas históricas reflejan el estado de publicación y los comandos de su época. [v1.7.0](docs/notas-v1.7.0.md) introdujo la demo de selección. También puedes consultar las notas de [v1.6.0](docs/notas-v1.6.0.md), [v1.5.0](docs/notas-v1.5.0.md), [v1.4.0](docs/notas-v1.4.0.md), [v1.3.0](docs/notas-v1.3.0.md) y [v1.2.0](docs/notas-v1.2.0.md).

## Licencia

Este proyecto se distribuye bajo la [licencia MIT](LICENSE).
