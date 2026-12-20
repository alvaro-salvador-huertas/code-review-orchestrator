# Revisión estática de cambios en Python, Java y C++

`review-diff` revisa un cambio que ya existe en Git. No inicia desarrollo,
no requiere que falle la aceptación y no incorpora ningún cambio. El flujo
de orquestación y sus registros anteriores quedan aparte.

## Primera revisión: el refactor de booking_batch

Usa Bash, Python 3.12, Git y `mktemp` desde la raíz del controlador. Para
comparar los commits de la [PR #25](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/25)
necesitas un clon con ambos objetos. Si descargaste los archivos sin `.git`,
sigue en la raíz de la extracción y sustituye cada `--repo .` por
`--repo "$REPO"`, con `REPO` apuntando a ese clon.

Si usas [v2.0.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/v2.0.0/docs/revision-diff.md),
lista con `--list-files --reviewable-only` y reabre sin `--format` para leer
el JSON. Las dos opciones nuevas de los ejemplos siguientes son posteriores.

Consulta las rutas antes de elegir. Hasta los nombres pueden ser privados.
Esta comparación local entre puntas funciona sin credenciales.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . \
  --base 8e6415f117d1056f560801574297890d5ead9e17 \
  --candidate 9318c5b02c20daa7362194f40a2e4c2ee36ce38d \
  --list-files --explain-exclusions
```

Busca `booking_batch.py` en `elegibles_por_metadatos`. Es la única ruta
modificada y no hay exclusiones. El filtro todavía no ha validado el
contenido ni elegido un archivo.

### Leer los materiales antes de autorizar una revisión

Selecciona el archivo de la PR #25 y fija tres criterios. El primer comando
de revisión valida el contenido y guarda una vista privada en un directorio
temporal nuevo. El segundo la reconstruye con Git local y la muestra en texto.
También puedes leer así una vista creada con `plan-pr-review preview`.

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

**Detente aquí.** Busca el aviso de privacidad y comprueba el parche y las
dos versiones completas. El ejemplo termina sin enviar datos, ejecutar el
candidato ni crear un registro de revisión.

La salida comienza así.

```text
Vista previa validada localmente · sin dictamen
Modelo invocado: no · código del candidato ejecutado: no
Pruebas ejecutadas: no · registro de revisión creado: no

Privacidad: el texto puede contener información privada.
La revisión incluye las versiones completas seleccionadas y el parche.

Origen: diff local entre puntas
Base efectiva: 8e6415f117d1056f560801574297890d5ead9e17
Candidato: 9318c5b02c20daa7362194f40a2e4c2ee36ce38d

Solo la selección · archivos: 1 · criterios: 3
1. booking_batch.py (modificado)
   Base: 74 líneas, 2213 bytes · Candidato: 79 líneas, 2265 bytes
```

Comprueba la selección y los criterios antes de compartir nada. El texto
puede contener datos privados, incluso en líneas sin cambios. Tras los
criterios aparecen todos los parches, las versiones completas con sus blobs
y SHA-256, las instrucciones del revisor y el esquema de respuesta. Una
versión vacía existe y ocupa cero bytes. El resumen solo cubre la selección.
En una PR o con `--merge-base` distingue la punta base del ancestro usado
para comparar. La reapertura no consulta GitHub ni confirma el estado actual
de las ramas. Las opciones del revisor indican lo solicitado o lo que quedó
sin fijar. Cada campo de la configuración efectiva requiere evidencia explícita
de la ejecución. Si falta evidencia válida o hay valores contradictorios,
ese campo queda como `no consta`.

El texto se escribe en UTF-8 sin recortar ni partir líneas largas. En los
bloques de datos, cada fila comienza con `  |` y, si tiene contenido, un
espacio separador. Cada LF abre otra fila, incluso al final. Un CRLF deja
`\r` al final de la fila anterior. Se conserva el Unicode imprimible y se
escapan las barras inversas (`\\`), tabuladores (`\t`), controles y marcas
de dirección (`\x..`, `\u....` o `\U........`). El esquema conserva la sintaxis
JSON. La terminal puede ajustar visualmente las líneas.

Conserva el archivo de `--save-preview` para reabrir o autorizar la revisión.
El JSON de materiales que imprime una vista local sin guardar carece de
`diff_local`. Si lo rediriges y lo pasas a `--from-preview`, obtendrás un 2.
Tampoco puedes reabrir el texto. Elige un destino nuevo para el guardado.
Si el archivo ya existe, se conserva y el comando devuelve 2.
Al reabrir la vista sin `--format` ni opciones de invocación, la inspección
muestra el JSON predeterminado. `--format json` produce los mismos bytes.
Ambos formatos explícitos se admiten una sola vez, solo al reabrir sin modelo.
Son incompatibles con la creación directa, snapshots, listados, guardado,
`--invoke-model` y `--output`.

Un 0 en esta inspección indica que se validó y mostró la vista. No implica
aprobación del código. Una combinación inválida o un fallo de validación
devuelve 2, con un diagnóstico en stderr y stdout vacío.

Para autorizar una revisión con modelo, omite `--format` y usa conjuntamente
`--invoke-model` y `--output`. Indica en `--output` un directorio de registro
que aún no exista.

#### Navegar por vistas largas con `less`

Si tienes `less`, puedes recorrer la vista del ejemplo sin guardar otra copia
del texto. Ejecuta el comando en la misma terminal.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . \
  --from-preview "$directorio/vista.json" --format text | less
```

- Para ir al primer parche, escribe `/^Parche` seguido de un espacio y pulsa
  Intro. Si hay más parches, pulsa `n` para ir al siguiente.
- Busca `/^Versiones completas` o `/^Instrucciones del revisor` y pulsa Intro.
- Pulsa `q` para salir.

El ancla `^` limita la búsqueda al comienzo de la línea. Las filas de datos
llevan un prefijo con `|`, incluso si contienen el mismo título.
Si sales antes de que termine la escritura, puedes interrumpirla. En Bash,
sin `pipefail`, el código de la tubería corresponde a `less`. Para comprobar
el código de la inspección, ejecuta el comando sin `| less`.

### Cuándo detenerse

En la [PR #85](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/85),
¿clasifica el filtro correctamente los archivos demasiado grandes y muestra
el inspector ese motivo junto a la ruta correspondiente? Comprueba primero
el inventario local en un clon con ambos commits.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . \
  --base 24c230bb9637148434007f11ad311ef5c3af1d4e \
  --candidate bd19da268e10f4b8ed9d4d4e80bef305a6ae06b3 \
  --list-files --explain-exclusions
```

El estado es `sin_propuesta`. De cinco rutas modificadas, solo
`code_review_orchestrator/planning/plan_pr_review.py` es elegible. Permitiría
examinar cómo el inspector incorpora los resultados del filtro a su respuesta.
La clasificación está en `code_review_orchestrator/diff_review/review_diff.py`.
Sus dos versiones (43.122 y 47.710 bytes) superan los 24 KiB por versión.
También se excluyen por tamaño `tests/test_review_diff.py` y
`tests/test_reviewer_configuration.py`, y por extensión `docs/revision-diff.md`.

Incluso si eligieras la única ruta elegible, faltaría la lógica que asigna
el motivo. Detén la revisión original o acótala a cómo se presenta el
resultado. En ese caso queda pendiente comprobar la clasificación.

### Autorizar una revisión de Booking

**Revisión opcional con modelo.** Solo si autorizas compartir los criterios,
las versiones completas y el parche, usa Codex CLI configurado con acceso al
servicio. La orden crea un registro privado en un directorio nuevo.
Vuelve a la terminal del ejemplo de Booking y comprueba que
`$directorio/vista.json` es la vista que quieres enviar.

```bash
mkdir -p runs &&
python3 -B -m code_review_orchestrator review-diff --repo . \
  --from-preview "$directorio/vista.json" --invoke-model --output runs/piloto-booking-01
```

El adaptador comprueba la CLI, reserva como máximo una invocación de revisor con
un límite de 180 s y usa una sesión de solo lectura. No hay reintentos
automáticos. El directorio conserva materiales, esquema, instrucciones, salida
original, eventos, diagnósticos y `resultado.json`. No publiques el registro.
Un código 0 en este modo significa informe disponible, incluso si contiene
hallazgos; no equivale a aprobación. Un 1 indica fallo de revisión, un 2 indica
entrada u operación inválida y un 130 indica interrupción del revisor.

### Entender qué rutas quedan fuera

Con `--list-files` obtienes en `archivos` todas las rutas modificadas y sus
estados. La lista queda vacía si coinciden los árboles. Si las ramas han
divergido, la comparación de puntas incluye cambios exclusivos de la base.
Añade `--reviewable-only` al listado local o al de una PR para ver las rutas
y estados que recibiría el planificador, aunque haya más de tres. Para la
vista, elige de uno a tres archivos distintos con `--file` y de uno a cinco
criterios con `--criterion` (de 1 a 500 caracteres sin contar los espacios
de los extremos).

Usa `--explain-exclusions` antes de planificar para distinguir un diff vacío
de un cambio sin archivos elegibles. Si ya tienes una propuesta guardada,
la misma opción en `inspect` separa las exclusiones del filtro de los archivos
elegibles que el plan dejó fuera. Ambos comandos imprimen JSON, funcionan
con Git local y no invocan al planificador ni al revisor. **Las rutas pueden
revelar información privada**, incluso las que nadie seleccionó.

Por ejemplo, desde un clon que contenga los commits de la [PR #84](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/84),
puedes examinar los tres cambios sin crear una propuesta.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . \
  --base 981aea81586be96a1fd0f7cadfe9ad766776befc \
  --candidate 9938e554fa63a3da634e4dc5fff92089ed368643 \
  --list-files --explain-exclusions
```

| Ruta | Resultado del filtro por metadatos |
|---|---|
| `code_review_orchestrator/diff_review/review_diff.py` | `tamano_excesivo` en la base (38.218 bytes) y el candidato (43.122 bytes) |
| `docs/revision-diff.md` | `extension_no_admitida` |
| `tests/test_readable_preview.py` | Elegible, añadido con 11.384 bytes |

El estado `sin_propuesta` indica que todavía no se consultó ninguna selección.
El listado acepta SHA completos o ramas locales. Compara las puntas salvo que
añadas `--merge-base`. No combines `--explain-exclusions` con `--reviewable-only`, `--pr-url`,
opciones de selección, vistas, formatos ni invocación.

Para examinar una propuesta local o de PR ya guardada, usa su ruta y el
repositorio con los objetos fijados. No se comprueba el estado remoto actual.
Puedes probarlo sin modelo con esta propuesta **sintética** para los mismos
commits. Guarda el JSON en un archivo nuevo `propuesta.json` y usa como
`REPO` el clon del ejemplo.

```json
{
  "version": 1,
  "pull_request": {
    "url": "https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/84",
    "base_rama": "981aea81586be96a1fd0f7cadfe9ad766776befc",
    "ancestro_comun": "981aea81586be96a1fd0f7cadfe9ad766776befc",
    "candidato": "9938e554fa63a3da634e4dc5fff92089ed368643"
  },
  "plan": {
    "archivos": ["tests/test_readable_preview.py"],
    "criterios": ["Comprobar el alcance de las pruebas de la vista textual."],
    "pregunta": null
  }
}
```

```bash
python3 -B -m code_review_orchestrator plan-pr-review inspect \
  --repo "$REPO" --from-proposal propuesta.json --explain-exclusions
```

- `comparacion` identifica el origen de la comparación, la base efectiva
  y el candidato. En una PR se compara desde el ancestro común.
- `total_cambiadas` suma `total_elegibles_por_metadatos` y `total_excluidas`.
  Las listas `elegibles_por_metadatos` y `excluidas` van ordenadas por ruta.
  Un renombre se trata como baja y alta.
- En un plan cerrado, `seleccionadas` conserva el orden del plan.
  `fuera_de_seleccion` contiene solo las demás elegibles. La suma de
  `total_seleccionadas` y `total_fuera_de_seleccion` es el total elegible.
  Con pregunta pendiente, ambas listas y sus
  totales son `null`. Una lista vacía indicaría una decisión ya conocida.
- En el ejemplo, el plan elige el archivo de pruebas. Quedan cero elegibles
  sin seleccionar y dos exclusiones. Eso no mide la cobertura
  del cambio. `contenido_validado` es `false` porque todavía falta comprobar
  el texto y los límites del material conjunto al preparar la vista.

#### Cómo interpretar cada exclusión

Cada entrada de `excluidas` conserva el estado del diff y el primer `motivo`
aplicable. El filtro sigue este orden y evita consultas para buscar causas
secundarias.

1. Modo Git, primero en la base y después en el candidato. Un enlace da
   `enlace_simbolico`, un gitlink da `submodulo` y cualquier otro modo
   incompatible da `tipo_no_admitido`.
2. Blob idéntico. Un cambio exclusivamente de permisos da `solo_modo`.
   `sin_cambio_de_contenido` cubre una entrada con el mismo modo y blob,
   que Git normalmente omite. Si también cambió el contenido, el filtro sigue.
3. Nombre. Más de 240 caracteres da `ruta_demasiado_larga`. Siguen
   `extension_no_admitida` y `ruta_no_admitida` para nombres que incumplen
   las reglas de ruta. Se mantienen las extensiones `.py`, `.java`, `.cpp`,
   `.h` y `.hpp` y se admiten espacios interiores.
4. Si el lado aparentemente ausente es un directorio, se indica
   `directorio_en_base` o `directorio_en_candidato`. Los hijos se clasifican
   por separado.
5. Tamaño. `tamano_excesivo` enumera en `superan_limite` los lados que
   superan 24.576 bytes por versión. En las rutas que llegan a este paso,
   `bytes_base` y `bytes_candidato` distinguen ausencia (`null`), archivo
   vacío (`0`) y tamaño positivo. En los descartes anteriores se omiten
   ambos campos. La opción no amplía el límite ni añade lenguajes.

En ambos comandos con `--explain-exclusions`, una ruta UTF-8 válida se
conserva en `ruta`, sin normalizar Unicode ni alterar un carácter U+FFFD
literal. Si el nombre contiene bytes no válidos en UTF-8, la entrada
excluida lleva `"ruta": null` y `ruta_bytes_hex` contiene **todos** los bytes
del nombre en hexadecimal. El JSON escapa los controles y los caracteres
no ASCII. Esta función recupera la identidad exacta de cada ruta en Python.

```python
def identidad(fila):
    if "ruta_bytes_hex" in fila:
        return bytes.fromhex(fila["ruta_bytes_hex"])
    return fila["ruta"].encode("utf-8")
```

El orden se calcula antes de sustituir la ruta por `null`. Se comparan los
nombres decodificados con UTF-8 y `surrogateescape`, sin normalizarlos.
Para reproducir ese orden usa `identidad(fila).decode("utf-8", "surrogateescape")`
como clave. La selección conserva el orden del plan. No uses solo `ruta`
como identificador ni interpretes como órdenes los valores de la salida.

El código de salida es 0 incluso si no hay elegibles. Con argumentos inválidos,
una selección incompatible o un error al consultar objetos necesarios se
devuelve 2, con diagnóstico en stderr y sin JSON parcial. Sin la opción,
los formatos anteriores se conservan.


### Guardar y reabrir el diff local

Si un nombre contiene espacios interiores, copia la ruta tal como aparece en
el listado y pásala entre comillas. Por ejemplo, con `REPO` apuntando al clon
y `BASE` y `CANDIDATO` a los SHA completos que quieres comparar:

```bash
python3 -B -m code_review_orchestrator review-diff --repo "$REPO" --base "$BASE" --candidate "$CANDIDATO" --list-files --reviewable-only
python3 -B -m code_review_orchestrator review-diff --repo "$REPO" --base "$BASE" --candidate "$CANDIDATO" \
  --file 'src diario/informe final.py' --criterion 'Comprueba el valor del informe.' \
  --save-preview vista-informe.json &&
python3 -B -m code_review_orchestrator review-diff --repo "$REPO" --from-preview vista-informe.json
```

Los diffs locales y de PR conservan cada espacio ASCII interior. Por ejemplo,
`informe final.py` e `informe  final.py` pueden identificar archivos distintos.

Para guardar otra copia de la selección de `booking_batch.py` y reabrirla
en JSON, utiliza la variable `revision` de la [vista de Booking](#leer-los-materiales-antes-de-autorizar-una-revisión)
en la misma terminal.

```bash
python3 -B -m code_review_orchestrator review-diff "${revision[@]}" --save-preview vista-local.json &&
python3 -B -m code_review_orchestrator review-diff --repo . --from-preview vista-local.json
```

Al guardar, `--base` y `--candidate` admiten tanto SHA completos como nombres
de ramas locales. El primer comando crea un archivo nuevo y deja stdout vacío.
En el JSON, `diff_local.base` y `diff_local.candidato` fijan las dos puntas
solicitadas. `diff_local` también registra los archivos y criterios elegidos.
Una vista de PR se identifica por `pull_request`, que también conserva la URL
y el ancestro común.

Usa `--merge-base` con `--base` y `--candidate` para ver qué cambió en la
candidata desde el ancestro común. Admite ramas locales y SHA completos en
listados, selección manual y `propose`. El historial debe estar completo y
tener un único mejor ancestro común. En este modo, el listado y `diff_local`
incluyen `ancestro_comun` y `materiales.commit_base` identifica ese commit.
Los artefactos anteriores, sin `ancestro_comun` en `diff_local`, comparan
directamente las dos puntas. Para una propuesta o vista ya guardada, la CLI
comprueba la procedencia con Git local y recupera de ella la pareja efectiva.

El segundo comando de Booking usa los objetos de Git local para reconstruir los
materiales y cotejarlos con la vista, junto con las instrucciones y el esquema.
Puedes mover las ramas entre ambos pasos. Después de inspeccionar la vista,
puedes autorizar la revisión añadiendo `--invoke-model --output revision-local`
al segundo comando. El directorio debe ser nuevo y se usarán las opciones de
revisor guardadas.

### Planificar una revisión local en castellano

Aquí `--invoke-planner` autoriza al planificador de revisiones. El revisor
necesita su propia autorización con `--invoke-model`. Para planificar tareas
de desarrollo, [`plan` con una petición](planificacion-proyectos.md) invoca
a otro planificador sin estas opciones.

Define `REPO` como la ruta al clon y `BASE` y `CANDIDATO` como ramas locales
o SHA completos. Usa Bash desde la raíz del orquestador. Los dos listados
son locales. El primero compara las puntas y el segundo toma como base el
ancestro común. Si las ramas han divergido, decide cuál responde a tu pregunta.

```bash
cambio=(--repo "$REPO" --base "$BASE" --candidate "$CANDIDATO")
python3 -B -m code_review_orchestrator review-diff "${cambio[@]}" --list-files --reviewable-only
python3 -B -m code_review_orchestrator review-diff "${cambio[@]}" --list-files --reviewable-only --merge-base
```

**Detente si faltan rutas imprescindibles.** Puedes consultar las
[exclusiones](#entender-qué-rutas-quedan-fuera) o elegir tú los archivos.
Ninguna de esas operaciones requiere un modelo.

**Planificación opcional con modelo.** El ejemplo elige el ancestro común.
Con Codex CLI configurado y acceso al servicio, `--invoke-planner` autoriza
una llamada con tu petición, las rutas elegibles, sus estados y las instrucciones
de planificación. El planificador no recibe los textos ni los parches.
Usa un nombre nuevo en un directorio físico. Se guardará una propuesta
con archivos y criterios o una pregunta pendiente.

```bash
python3 -B -m code_review_orchestrator plan-pr-review propose "${cambio[@]}" --merge-base \
  --request 'Revisa si al cancelar un pedido se recupera el stock.' \
  --invoke-planner --save-proposal propuesta-pedido.json
```

**Inspección local.** Comprueba los SHA efectivos, la selección y las rutas
que quedan fuera. `inspect` funciona con Git local, incluso sin un directorio
temporal escribible. Si hay una pregunta, la selección sigue siendo desconocida.

```bash
python3 -B -m code_review_orchestrator plan-pr-review inspect --repo "$REPO" \
  --from-proposal propuesta-pedido.json --explain-exclusions
```

**Solo si hay una pregunta y autorizas otra llamada.** Lee la pregunta y adapta
la respuesta. `answer` usa los objetos locales y envía al planificador de Codex
la petición, las aclaraciones en orden y el inventario elegible. Guarda el
resultado en otro archivo. Si ya hay un plan cerrado, omite este paso.

```bash
python3 -B -m code_review_orchestrator plan-pr-review answer --repo "$REPO" \
  --from-proposal propuesta-pedido.json \
  --answer 'Al cancelar, deben devolverse todas las unidades del pedido.' \
  --invoke-planner --save-proposal pedido-aclarado.json
```

**Solo con un plan cerrado.** Si respondiste, repite `inspect` sobre
`pedido-aclarado.json` y usa ese archivo en lugar de `propuesta-pedido.json`
en el bloque siguiente. Si persiste una pregunta, detente. Revisa y, si
procede, ajusta `plan.archivos` y `plan.criterios` en el JSON antes de crear la vista.

```bash
python3 -B -m code_review_orchestrator plan-pr-review preview --repo "$REPO" \
  --from-proposal propuesta-pedido.json --save-preview vista-pedido.json &&
python3 -B -m code_review_orchestrator review-diff --repo "$REPO" \
  --from-preview vista-pedido.json --format text
```

El guardado comprueba los textos y prepara los parches. La reapertura los
reconstruye. Ambas operaciones son locales y no invocan al revisor.

## Vista previa de una pull request de GitHub

**Consulta de metadatos.** Necesitas un clon completo con los objetos, red
y `gh` con acceso de lectura. Al usar `--pr-url` autorizas consultar la PR
en GitHub. El controlador obtiene las puntas, calcula el ancestro común con
Git local y muestra el inventario. No envía fuentes a un modelo.

```bash
pr=https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/42
python3 -B -m code_review_orchestrator review-diff --repo . --pr-url "$pr" --list-files
```

El listado imprime en stdout un JSON con `url`, `base_rama`, `ancestro_comun`,
`candidato` y `archivos`. Este último contiene pares de `ruta` y `estado`
ordenados por ruta, de cualquier tipo de archivo. Si los árboles coinciden,
`archivos` es una lista vacía. Los estados son `añadido`, `eliminado`,
`modificado`, `cambio_de_tipo`, `cambio_de_modo` y `cambio_de_modo_y_contenido`.
Un cambio del bit ejecutable cuenta como cambio de modo. Un traslado figura
como baja de la ruta anterior y alta de la nueva. La consulta lee los
metadatos de los árboles Git. Para revisar el contenido, elige después hasta
tres rutas con extensión `.py`, `.java`, `.cpp`, `.h` o `.hpp`. Puedes mezclar
lenguajes en la misma revisión. Las instrucciones nombran los de la selección.

Con `gh` configurado para leer la PR, `pull_request` muestra el SHA de la rama base,
el del candidato y su ancestro común. El diff compara ese ancestro con el candidato,
incluso si la rama base ha avanzado. Repite `--file` y `--criterion` para ampliar
la selección. Tanto el listado como
la vista previa requieren un historial completo. Si la copia es superficial, necesitarás descargar el historial.
Solo si autorizas conectar con el remoto y actualizar el clon, ejecuta
`git fetch --unshallow` en él y repite la consulta. Si faltan objetos
locales, el diagnóstico indica el comando para traerlos.

**Guardado con nueva consulta a GitHub.** Comprueba que `review_diff.py`
figura en el listado de la PR #42. Si autorizas repetir la consulta con `gh`,
guarda la vista en un archivo nuevo. Revisa después las puntas guardadas
porque la PR puede cambiar entre consultas.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . --pr-url "$pr" \
  --file review_diff.py --criterion 'Preservar la ruta del registro.' \
  --save-preview vista-pr-42.json
```

La versión v1.4.0 permitía seleccionar módulos Python modificados que existían
en ambos commits. También se admiten ahora altas y bajas en PR y diffs locales.
Como ejemplo independiente, si tu PR incorpora `src/calculo.py`, elimina
`src/legado.py` y adapta `src/cli.py`, define `PR_URL` y apunta `REPO`
al clon de esa PR. Usa el mismo `--repo "$REPO"` al reabrir `vista-modulos.json`.
Solo si autorizas consultar sus referencias mediante `gh`, guarda esta otra
vista local sin modelo.

```bash
python3 -B -m code_review_orchestrator review-diff --repo "$REPO" --pr-url "$PR_URL" \
  --file src/calculo.py --file src/legado.py --file src/cli.py \
  --criterion 'Comprobar que la CLI usa el módulo nuevo y conserva el cálculo anterior.' \
  --save-preview vista-modulos.json
```

En cada entrada de `materiales.archivos`, `base: null` indica un alta y
`candidato: null` una baja. El diff marca el lado ausente con `/dev/null`.
Cada lado presente conserva su blob Git, SHA-256 y texto completo, incluso si
el archivo tiene cero bytes. Cada cita debe corresponder a una línea del
archivo y del lado indicados. Un archivo vacío carece de líneas citables.

Para volver a comprobar la vista de la PR #42, indica el JSON y la copia local
que contiene sus objetos Git. Puedes usar otro clon. Tanto la inspección como
la invocación requieren que el clon indicado en `--repo` tenga el historial
completo. La CLI recupera los SHA, los archivos, los criterios y las opciones
del revisor. Recalcula el ancestro común y coteja los materiales, las
instrucciones y el esquema antes de mostrar la vista reconstruida.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . --from-preview vista-pr-42.json
```

**Punto de parada.** Solo si autorizas enviar la vista de la PR #42 a un
revisor de Codex, con la CLI configurada y acceso al servicio, ejecuta el
siguiente bloque. Se compartirán los criterios, las versiones completas y
el parche. El registro privado se guardará en el directorio nuevo `revision-42`.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . --from-preview vista-pr-42.json --invoke-model --output revision-42
```

Ambos comandos usan Git local y omiten la consulta a GitHub. El campo
`comando_vista_previa` describe cómo repetir el diff con SHA explícitos.
Los comandos de módulo se ejecutan desde la raíz del controlador. Las vistas
anteriores pueden incluir la ruta del script que las generó. `--from-preview`
reconstruye la vista con sus metadatos de Git e ignora ese comando guardado. Si falta un objeto o el contenido reconstruido
difiere, la CLI se detiene antes de crear el registro. Los criterios y la selección
del revisor proceden del JSON guardado: revísalos junto con el código.

### Ejemplo Java con reservas de palcos

Desde la raíz del orquestador, define `REPO` como la ruta al clon completo
del proyecto Java y `PR_URL` como la URL de su PR. En este ejemplo la PR
añade `Reserva.java` y modifica `GestorReservas.java`. Si están dentro de un
paquete, usa en `--file` las rutas relativas que muestre el primer comando.
Solo si autorizas consultar los metadatos en GitHub con `gh` y acceso de
lectura, pide el listado. Necesitas red y los objetos Git locales.

```bash
python3 -B -m code_review_orchestrator review-diff --repo "$REPO" --pr-url "$PR_URL" --list-files
```

Si las rutas coinciden y autorizas repetir la consulta a GitHub, guarda
las fuentes seleccionadas y el parche en una vista nueva, sin modelo.

```bash
python3 -B -m code_review_orchestrator review-diff --repo "$REPO" --pr-url "$PR_URL" \
  --file Reserva.java --file GestorReservas.java \
  --criterion 'Comprueba si se puede reservar dos veces el mismo palco para la misma fecha' \
  --save-preview vista-reservas.json
```

Comprueba la vista con Git local, sin consultar GitHub ni invocar al revisor.

```bash
python3 -B -m code_review_orchestrator review-diff --repo "$REPO" --from-preview vista-reservas.json
```

Para probar el recorrido completo en un repositorio temporal con `gh` y revisor simulados:

```bash
python3 -B -m unittest -v tests.test_reviewer_configuration.ReviewerConfigurationTests.test_java_pr_lists_saves_and_reviews_reservas_offline
```

El simulador comprueba qué materiales, instrucciones y esquema recibe, y
devuelve un hallazgo con una cita prefijada que el controlador valida. La
calidad del diagnóstico de un modelo requiere una evaluación aparte.

### Planificar desde una petición en castellano

Para la misma PR Java, define `REPO` y `PR_URL` como en el ejemplo anterior.
Desde la raíz del orquestador, usa un nombre nuevo para cada salida.
En `propose` y `answer`, guarda la propuesta en un directorio físico, sin
enlaces simbólicos en sus componentes.

**Consulta remota y planificación con modelo.** Ejecuta el bloque solo si
autorizas ambas operaciones. Con red y `gh` en lectura, el controlador
consulta las puntas de la PR. Con Codex CLI configurado, `--invoke-planner`
autoriza una llamada con la petición y las rutas y estados elegibles, junto
con instrucciones y un esquema. Trabaja en un directorio temporal fuera
del clon. La propuesta contendrá una pregunta o un plan. Los textos y
parches se preparan después, al generar la vista.

```bash
python3 -B -m code_review_orchestrator plan-pr-review propose --repo "$REPO" --pr-url "$PR_URL" \
  --request 'Comprueba si se puede reservar dos veces el mismo palco para la misma fecha' \
  --invoke-planner --save-proposal propuesta-reservas.json
```

Examina la propuesta con Git local. Si hay una pregunta, pasa a
[responderla](#responder-a-una-pregunta-guardada) o detente.

```bash
python3 -B -m code_review_orchestrator plan-pr-review inspect --repo "$REPO" \
  --from-proposal propuesta-reservas.json --explain-exclusions
```

El controlador incorpora a `pull_request` la URL y los tres SHA obtenidos.
Conserva esos metadatos. Puedes editar `plan.archivos` (de una a tres rutas
del diff) y `plan.criterios` (de uno a cinco textos). Por ejemplo, concreta
el criterio como «Comprueba que rechazar una reserva duplicada conserva la
reserva original». Solo con el plan cerrado, prepara
e inspecciona la vista local sin invocar al revisor.

```bash
python3 -B -m code_review_orchestrator plan-pr-review preview --repo "$REPO" \
  --from-proposal propuesta-reservas.json --save-preview vista-planificada.json &&
python3 -B -m code_review_orchestrator review-diff --repo "$REPO" --from-preview vista-planificada.json
```

### Responder a una pregunta guardada

Si `propuesta-reservas.json` contiene una pregunta, lee `plan.pregunta`
y adapta la respuesta al caso. Con Git local y Codex CLI configurado para
acceder al servicio, `--invoke-planner` autoriza una nueva llamada y guarda
otra propuesta. No se repite la consulta a GitHub. El planificador recibe la petición
original, las parejas de pregunta y respuesta en orden y el inventario elegible
reconstruido con Git local. Las preguntas nuevas (v2) guardan ese contexto.
Para una pregunta antigua (v1), añade `--request 'Petición original completa'`
al comando siguiente. Las peticiones y respuestas del usuario admiten hasta
16 000 caracteres cada una. La propuesta JSON, incluido el contexto acumulado,
debe caber en 32 KiB.

```bash
python3 -B -m code_review_orchestrator plan-pr-review answer --repo "$REPO" \
  --from-proposal propuesta-reservas.json \
  --answer 'Comprueba dos solicitudes para el mismo palco y la misma fecha.' \
  --invoke-planner --save-proposal propuesta-aclarada.json
```

Si hay otra pregunta, puedes contestarla con otro `answer` indicando
`propuesta-aclarada.json` como entrada y un nombre de salida nuevo. Si ya hay
un plan cerrado, comprueba `plan.archivos` y `plan.criterios` en su JSON.
Si hubo varias rondas, sustituye `propuesta-aclarada.json` en el siguiente
bloque por el nombre del archivo que contiene el plan cerrado.

```bash
python3 -B -m code_review_orchestrator plan-pr-review preview --repo "$REPO" \
  --from-proposal propuesta-aclarada.json --save-preview vista-aclarada.json &&
python3 -B -m code_review_orchestrator review-diff --repo "$REPO" --from-preview vista-aclarada.json
```

`answer` y `preview` usan los SHA guardados aunque avance la PR y funcionan
con `gh` deshabilitado. Los planes v1 también se pueden abrir con `preview`.
Inspecciona los archivos completos, los criterios y las instrucciones de la vista.
Solo si autorizas compartir las versiones completas, los criterios y el
parche mediante Codex CLI con acceso al servicio, añade
`--invoke-model --output revision-reservas` al último comando. Usa un
directorio nuevo para el registro privado.

## Selección explícita y trazabilidad del revisor

`--model`, `--provider` y `--reasoning-effort` son opcionales tanto en la vista
previa como en la revisión. Si se omiten, no se envían opciones de selección:
se conserva la resolución habitual de Codex. No cambia el prompt, los materiales,
el esquema, la política de aprobación `never`, el aislamiento ni el límite de
180 s. La vista previa sin opciones conserva su formato; con opciones añade
`seleccion_revisor` fuera de los materiales enviados al revisor.

Ejemplo **ilustrativo**, sin invocación. Usa la selección `revision` de Booking.
`modelo-ejemplo` y `proveedor_ejemplo`
no identifican un modelo o servicio recomendado. Sustitúyelos por identificadores
que admita tu instalación; el proveedor debe existir previamente.

```bash
python3 -B -m code_review_orchestrator review-diff "${revision[@]}" \
  --model modelo-ejemplo --provider proveedor_ejemplo --reasoning-effort high
```

Se reutilizan las validaciones de `codex_model_options()`. El modelo es un ID
ASCII de hasta 200 caracteres y el esfuerzo debe pertenecer a
`none`, `minimal`, `low`, `medium`, `high`, `xhigh`, `max` o `ultra`. La aceptación
del esfuerzo por un modelo concreto depende de Codex y del servicio.
El proveedor admite un ID ASCII de hasta 64 caracteres, comenzando por letra
o `_` y continuando con letras, dígitos, `_` o `-`; no admite URLs, definiciones,
perfiles ni fragmentos de configuración.

`openai` es el ID incorporado. Para otro ID se comprueba una cabecera estándar
`[model_providers.ID]` (también con el ID entre comillas simples o dobles) en
`$CODEX_HOME/config.toml`, o `~/.codex/config.toml` si no se fija `CODEX_HOME`.
La comprobación inspecciona como máximo 256 KiB, con líneas de hasta 4096 bytes,
sin interpretar ni registrar los valores privados. Descarta cabeceras aparentes
dentro de cadenas multilínea; si se supera el límite antes de encontrar la tabla,
rechaza la selección. No busca definiciones en otros archivos o en perfiles.
Codex sigue siendo responsable de validar la definición y su autenticación.
Sin proveedor explícito no se consulta ese archivo. Los argumentos inválidos
se rechazan antes de crear la salida o reservar una llamada.

La interfaz se comprobó sin modelos con `codex --version`, `codex --help` y
`codex exec --help` de **codex-cli 0.170.0**. Se construyen listas de argumentos:
`--model ID`, `--config 'model_reasoning_effort="high"'` y
`--config 'model_provider="ID"'`. El último mecanismo corresponde a la
[configuración oficial de proveedores](https://developers.openai.com/codex/config-advanced/);
véanse también la [referencia de configuración](https://developers.openai.com/codex/config-reference/)
y la [referencia de CLI](https://developers.openai.com/codex/cli/reference/).
Las comprobaciones locales de versión y ayuda siguen precediendo cada llamada.

Los nuevos `resultado.json` tienen `version_registro: 2` y un objeto
`configuracion_revisor` con tres evidencias separadas:

- `solicitada`: los valores elegidos, o `no fijado por el lanzador` para cada
  opción omitida.
- `argumentos_cli`: las opciones de selección extraídas del comando realmente
  enviado. El comando completo queda en `revisor.comando` y en
  `revisor/resultado.json`; una selección solicitada sin ejecución no produce
  argumentos enviados.
- `efectiva`: modelo, proveedor y esfuerzo como `no consta` salvo evidencia
  explícita de ejecución, con `procedencia` por campo. Una opción enviada no
  demuestra qué aplicó el servicio.

El lector inspecciona como máximo el primer MiB de `revisor/eventos.jsonl`,
con líneas de hasta 64 KiB. Solo acredita campos estructurados de un evento
`response.completed`: `response.model`, `response.provider` y
`response.reasoning.effort`. Esta CLI puede no emitirlos, y `provider` es
opcional: no se presupone su presencia ni se deduce del modelo. La procedencia
conserva únicamente archivo, línea, tipo de evento, campo y valor. No acredita
opciones de `session_configured`, texto libre de ítems ni parámetros solicitados.
Los campos inválidos, ausentes o contradictorios quedan `no consta`. No se
copian cuerpos de respuesta, credenciales ni configuración privada al resumen.
Un fallo auxiliar de lectura no cambia el resultado del proceso.

Por ejemplo, esta parte de un **registro sintético** representa opciones
enviadas sin evidencia de parámetros efectivos:

```json
{
  "solicitada": {"modelo": "modelo-ejemplo", "proveedor": "openai", "esfuerzo": "high"},
  "argumentos_cli": ["--model", "modelo-ejemplo", "--config", "model_reasoning_effort=\"high\"", "--config", "model_provider=\"openai\""],
  "efectiva": {"modelo": "no consta", "proveedor": "no consta", "esfuerzo": "no consta", "procedencia": []}
}
```

## Diagnóstico opcional del timeout

`run_process()` e `invoke_reviewer()` admiten `timeout_diagnostics=False`.
Solo `review-diff` lo activa para la ejecución principal del revisor,
tanto en el modo diff como en snapshot. Las comprobaciones previas de la
CLI y los demás flujos conservan el comportamiento anterior. El límite sigue
siendo **180 s**, con la misma terminación del grupo de procesos y sin reintentos.

Al detectar un timeout se añade el objeto opcional `diagnostico_timeout` al
registro del proceso (`revisor/resultado.json`) y al revisor del resumen
(`resultado.json`). Incluye `inicio_utc`, `timeout_utc` y
`duracion_monotonica_segundos`, medidos hasta detectar el timeout, antes de
detener el proceso. Si `CLOCK_BOOTTIME` está disponible en ambas muestras,
incluye también `duracion_boottime_segundos`; si falta o falla, se omite esa
clave. Estas observaciones **no atribuyen una causa** a la diferencia entre
los relojes. Los campos existentes `inicio_utc`, `fin_utc` y
`duracion_segundos` conservan su significado, incluida la limpieza del proceso.
Los registros antiguos sin el nuevo objeto siguen siendo válidos.

Tras detener el proceso, `eventos_jsonl` resume como máximo los últimos
**64 KiB** de `revisor/eventos.jsonl`. Descarta la primera línea si empieza
antes de la cola leída y busca hacia atrás el último objeto JSON completo
con un `type` de texto. Guarda únicamente ese tipo (`ultimo_evento.tipo`) y,
si existe, el tipo de su ítem (`ultimo_evento.tipo_item`), sin textos,
comandos, identificadores ni otros contenidos del evento.

Los tipos deben ser codificables en UTF-8 estricto: si `type` contiene un
sustituto Unicode aislado (por ejemplo, `\ud800`), se descarta ese evento y se
sigue buscando hacia atrás. Si solo `item.type` es inválido, se conserva el
tipo del evento y se omite `tipo_item`. Los tipos válidos conservan su formato;
estos campos inválidos no impiden guardar el timeout en ambos resúmenes JSON.

`cola_limitada` indica que se leyó solo una cola. `estado` distingue `vacio`,
`leido`, `sin_evento_completo`, `linea_incompleta` y `error_lectura`. Una última
línea sin salto final que no se puede decodificar como JSON se marca como
`linea_incompleta`; se conserva el evento completo anterior si cabe en la
cola. Un JSON válido sin salto final cuenta como completo. Si toda una línea
queda fuera del límite, no se reconstruye ni se busca fuera de la cola.
Un fallo de lectura conserva el timeout, sus tiempos y su código de salida.

Ejemplo sintético con relojes simulados (sin inferencia de causa):

```json
{
  "inicio_utc": "2026-01-01T00:00:00Z",
  "timeout_utc": "2026-01-01T00:06:40Z",
  "duracion_monotonica_segundos": 180,
  "duracion_boottime_segundos": 400,
  "eventos_jsonl": {
    "estado": "linea_incompleta",
    "cola_limitada": false,
    "ultimo_evento": {"tipo": "item.completed", "tipo_item": "agent_message"}
  }
}
```

Pruebas con relojes simulados, registros antiguos y un proceso local que emite
un evento y agota un timeout corto, sin invocar modelos:

```bash
python3 -B -m unittest discover -s tests -p test_timeout_diagnostics.py -v
python3 -B -m unittest discover -s tests -p test_review_diff.py -v
python3 -B -m unittest discover -s tests -p test_review_snapshot.py -v
```

## Qué puede confirmar la herramienta

El [protocolo de evaluación con ocho diffs Python](evaluacion-review-diff.md)
prepara casos congelados, vistas previas y puntuación con juicio humano. Su modo
de comprobación usa informes sintéticos. Cada campaña con modelo requiere
revisar los casos y expectativas y autorizar su lanzamiento por separado.

El controlador comprueba que la cita devuelta aparece en la línea y versión
indicadas y que el revisor no modificó su copia de los materiales. Una cita
exacta no valida el impacto del hallazgo. Clasifica cada propuesta como
**confirmada**, **descartada** o **pendiente**; anota la reproducción o la razón.
Si no hay hallazgos, solo significa que el revisor no informó de ninguno.
La herramienta no ejecuta ni acredita pruebas del cambio.

Selecciona de uno a tres archivos UTF-8 de Python, Java o C++ añadidos, eliminados o
modificados. Cada versión presente debe ser un archivo regular de hasta
24 KiB. El límite de material combinado es de 160 KiB. La comparación usa
rutas explícitas y commits identificados por su SHA completo. Si se mueve un
módulo, puedes seleccionar la ruta antigua como baja y la nueva como alta.

El modo de solo lectura no es una garantía de confidencialidad ni un
aislamiento para repositorios no confiables. Usa repositorios locales de
confianza y selecciona únicamente material propio que tengas permiso para
enviar al servicio. No incluyas credenciales, código de terceros no autorizado
ni enunciados restringidos. Los registros pueden contener material sensible.

Para probar el piloto sin modelos:

```bash
python3 -B -m unittest discover -s tests -p test_review_diff.py -v
```

Antes de usarlo en más tareas, mide en cada revisión el tiempo que te lleva
comprobar el informe, cuántos hallazgos confirmas, cuántos descartas y si
cambiaste algo por lo que encontraste. Conserva solo evidencia publicable
cuando resumas el experimento.

## Una versión C++ sin historial de cambios

El modo `--snapshot SHA_COMPLETO` revisa una única versión de archivos `.cpp`,
`.h` y `.hpp`. No usa `--base` ni `--candidate`: no hay base artificial, diff
ni afirmaciones de regresión. Puede utilizarse con el único commit de una
copia local mínima; no hace falta inicializar Git en la entrega original.

Desde la raíz del orquestador, la vista previa se obtiene así (sustituye el
repositorio y el SHA por los de tu copia):

```bash
python3 -B -m code_review_orchestrator review-diff \
  --repo /ruta/a/copia-local \
  --snapshot SHA_COMPLETO \
  --file src/estructura.cpp --file include/estructura.h \
  --criterion 'Comprobar los invariantes documentados de la estructura.'
```

Los materiales contienen `modo: snapshot`, `commit_snapshot` y una sola
versión completa por archivo bajo `snapshot`, con blob y SHA-256. La respuesta
utiliza `lado: snapshot`; se validan las citas literales contra sus líneas,
con los mismos límites de archivos, tamaño y hallazgos que la revisión de diffs.
En este modo las rutas no admiten espacios.
Incluye explícitamente las cabeceras propias necesarias: no se recopilan
dependencias, enunciados ni pruebas automáticamente.

La vista previa no llama al modelo. Solo si autorizas enviar los criterios y
las fuentes completas mediante Codex CLI configurado con acceso al servicio,
añade `--invoke-model --output /ruta/a/registro-nuevo`. Se crea un registro
privado con una invocación como máximo y sin reintentos. La revisión estática no compila ni ejecuta C++.

Pruebas enfocadas sin modelos (las invocaciones del revisor se simulan):

```bash
python3 -B -m unittest discover -s tests -p test_review_snapshot.py -v
python3 -B -m unittest discover -s tests -p test_review_diff.py -v
```
