# Comparar dos revisiones guardadas

Ejecuta todos los comandos desde la raíz de Code Review Orchestrator, donde
está la carpeta `code_review_orchestrator/`. Así Python 3.12 encuentra el
módulo en esta copia. Para probar la demo también necesitas Git.

```bash
python3 -B examples/compare_review_runs/demo.py
```

El revisor simulado guarda dos informes en un repositorio temporal. Entre
revisiones se añade una cabecera a `report final.py`. Verás una coincidencia
del hallazgo de la línea 2 con el de la línea 3. Se muestran la ruta, el
contexto literal y la coincidencia del mensaje que respaldan el emparejamiento.
La demo usa Git local y funciona sin red, credenciales, modelos ni Podman.

Si los datos están en otra carpeta, pasa sus rutas entre comillas sin cambiar
de directorio. `inventory --root` busca en la colección de registros. Cada
registro es un directorio de salida de `review-diff`. En `compare` e `history`,
`--repo` señala el repositorio Git local que conserva los commits revisados.
Usa `--repo .` solo si están en el propio repositorio del controlador.

## Buscar las revisiones guardadas de un candidato

¿En qué registros se revisó este commit y qué archivos seleccionó cada
revisión? Desde la raíz del clon, prueba el recorrido con dos candidatos
consecutivos y tres informes de un revisor simulado.

```bash
python3 -B examples/compare_review_runs/demo.py --buscar
```

La demo busca las dos revisiones del segundo candidato, elige la que cubre
`report final.py` y pasa los directorios encontrados al comparador para
mostrar el resumen Markdown. Puedes conservar los datos en un temporal y
repetir la consulta para el segundo candidato.

```bash
carpeta=$(mktemp -d) &&
python3 -B examples/compare_review_runs/demo.py --buscar --output "$carpeta/demo" &&
python3 -B -m code_review_orchestrator inventory --root "$carpeta/demo/revisiones guardadas" \
  --candidate b748c8bb2b3f0b9e35ac393085832930fabf85dd --format json
```

Indica el SHA completo en minúsculas (40 o 64 dígitos hexadecimales). En
texto, cada directorio absoluto aparece en una línea que se puede copiar
como argumento de `--anterior` o `--posterior` de `python3 -m code_review_orchestrator compare`.
En JSON usa `registros[].directorio` directamente. Elige por base, selección
y estado del informe. Dos ubicaciones pueden contener copias de una revisión.

La búsqueda incluye la propia raíz y los directorios anidados, omite
`.git` y no sigue enlaces a directorios dentro de la colección. Reconoce
los registros de diff v1 y v2 del comparador. El SHA y la selección
proceden de los materiales validados. Si un registro fallido o interrumpido
carece de materiales, puede identificarse por sus metadatos `diff_local`
validados. En ese caso la selección es desconocida. Un informe incompleto
tiene `hallazgos: null` aunque se pueda identificar su candidato.

El código **0** indica una búsqueda completa, incluidas cero coincidencias.
Con **1**, stdout conserva las ubicaciones verificadas y stderr identifica
las incidencias, también disponibles en el JSON. Puede haber más coincidencias
en los registros o subdirectorios que no se pudieron interpretar o leer.
Con **2**, el SHA o la raíz son inválidos y el diagnóstico va a stderr.

## Encontrar informes por archivo sin conocer el candidato

¿Qué revisiones seleccionaron `src/informe final.py` y cuáles terminaron con
un informe disponible? Prueba el inventario desde la raíz del clon con datos
sintéticos y un revisor simulado local.

```bash
python3 -B examples/compare_review_runs/demo.py --inventario
```

La demo enumera tres ubicaciones. El filtro por ruta y estado devuelve dos.

```text
Selección exacta de src/informe final.py con informe disponible:
  inicial · 4b4a7eac82875355d86e99d7a7107a60ec515a36 · hallazgos: 0
  cálculo · 5b39a68185d5af8b03d15c376cd32f5775128d3e · hallazgos: 1
```

El candidato de la primera es la base de la segunda. La demo pasa ambos
valores de `registros[].directorio` a `python3 -m code_review_orchestrator compare` como
`--anterior` y `--posterior`. En el Markdown aparece el hallazgo del
subtotal en la línea 3. La ubicación que seleccionó `tests/informe final.py`
queda fuera de esta consulta.

Puedes repetir el filtro en JSON y conservar los informes en un temporal.

```bash
carpeta=$(mktemp -d) &&
python3 -B examples/compare_review_runs/demo.py --inventario --output "$carpeta/demo" &&
python3 -B -m code_review_orchestrator inventory --root "$carpeta/demo/revisiones guardadas" \
  --inventory --selected-path 'src/informe final.py' --status informe_disponible --format json
```

Usa `--inventory` sin filtros para ver toda la colección, o añade uno o ambos
filtros. Si ya conoces el SHA, usa `--candidate SHA`. Cada fila representa
una ubicación, incluidas las copias. Las filas se ordenan por directorio.
Para dos diffs consecutivos, comprueba qué candidato es la base del siguiente
antes de asignar los papeles anterior y posterior. **Seleccionado** significa
que la ruta exacta figura en los materiales archivados. **Cero hallazgos** es el
recuento de todo un informe disponible. **Selección desconocida** significa
que faltan los materiales que permitirían decidir si se seleccionó la ruta.
Los materiales válidos acreditan de uno a tres archivos. Si la selección
es desconocida, el JSON devuelve `archivos: null`.

El inventario usa los estados `informe_disponible`, `interrumpida` y
`fallo_tecnico`. En los dos últimos, `hallazgos` vale `null`. Si el SHA solo
consta en los metadatos del intento, `origen_candidato` vale `"diff_local"`
y `archivos` vale `null`. Si el intento tampoco conservó esos
metadatos, se muestra su estado con candidato y base desconocidos. Las
revisiones identificadas como instantáneas quedan fuera del inventario de diffs.

El código **0** indica que se pudo responder a la consulta, incluso con cero
filas. Si el filtro de ruta queda indeterminado en ubicaciones que cumplen
el filtro de estado, el código es **1**, `estado` vale `"incompleta"` y
`sin_clasificar` cuenta esas ubicaciones. Una carpeta ilegible también
produce **1** y aparece en `incidencias`. Su contenido es desconocido y
no se suma a ese contador. En ambos casos stdout conserva las coincidencias
confirmadas y stderr explica la limitación. Los argumentos inválidos
producen **2** con el diagnóstico en stderr.

### Qué ubicaciones entran en la búsqueda

Ambos modos buscan intentos de revisión estática guardados. Reconocen su
procedencia antes de validar el informe. Sirven de indicio los materiales
con su resultado, o los materiales o el esquema junto al directorio del
revisor, las instrucciones archivadas o la reserva. También cuenta la ruta
`revisor/respuesta_original.json`. Si solo queda el resultado, pueden
reconocer la cabecera histórica por `respuesta` y `revisor`, o por los
datos del intento que acompañan a la versión o a los metadatos de revisión.
Así se puede advertir de un campo perdido sin atribuir hallazgos a la copia.

| Evidencia que queda | Efecto para la consulta |
|---|---|
| Materiales validados e informe disponible | Una fila con el SHA, la selección exacta y el recuento de hallazgos, incluido cero. |
| Intento interrumpido válido sin materiales | `hallazgos` y `archivos` valen `null`. Un `diff_local` válido permite identificar al candidato. Sin identidad, el inventario muestra el intento y la búsqueda por SHA comunica una incidencia. |
| Copia reconocible sin resultado, con un campo obligatorio inválido o con identidades contradictorias | Una incidencia identifica el directorio y el motivo. Se conservan las demás filas verificadas. |
| Materiales validados de instantánea | Si falta el resultado, bastan para excluir la copia. Si se conserva, se valida el intento antes de excluirlo. Una identidad de diff o un hallazgo del lado candidato en ese informe contradice el modo y produce una incidencia. |
| Solo insumos de preparación, una reserva suelta, una propuesta o una vista previa | Faltan indicios de una ejecución archivada. La ubicación se omite. |

El límite de lectura de `resultado.json` es de **131.072 bytes**. Superarlo
en una revisión reconocible produce una incidencia. Un resultado grande
aislado se omite porque planes y evaluaciones usan el mismo nombre.
Un resultado que se intenta leer dentro del límite y resulta ilegible
también puede generar un aviso si no se ha podido determinar su procedencia.

**Completa** significa que se pudo responder para las ubicaciones reconocibles
dentro de estos límites. Con código **1** puedes pasar las ubicaciones
verificadas al comparador. Investiga las incidencias y, al filtrar por ruta,
el contador `sin_clasificar` antes de afirmar que has localizado todas las
coincidencias. Una selección desconocida deja abierta la posibilidad de que
se seleccionara el archivo.

## Guardar una pareja del inventario y repetir la comparación

Para elegir una vez qué ubicación es anterior y cuál es posterior, prueba
la demo desde la raíz del clon. Genera informes sintéticos con fixtures
locales, filtra por `src/informe final.py`, guarda la elección y muestra
el Markdown. El listado empieza por `later`. La comparación empieza por
`older`, la ubicación elegida como anterior.

```bash
python3 -B examples/compare_review_runs/demo.py --seleccion
```

Para conservar los datos y repetir la elección, usa Bash y `mktemp`. Si
personalizas `TMPDIR`, indica una ruta absoluta sin enlaces simbólicos.
Sigue en la misma terminal y detente si falla algún paso.

La demo deja en `$carpeta/demo` el inventario `inventario.json`, el plan `pareja.json`,
los registros bajo `revisiones guardadas/` y el repositorio `repo.git`. Aquí
guardas una segunda elección en `$carpeta/mi-pareja.json`.

```bash
carpeta=$(mktemp -d) &&
python3 -B examples/compare_review_runs/demo.py --seleccion --output "$carpeta/demo" &&
python3 -B -m code_review_orchestrator select --inventario "$carpeta/demo/inventario.json" \
  --anterior 'revisiones guardadas/older' --posterior 'revisiones guardadas/later' \
  --guardar "$carpeta/mi-pareja.json" &&
python3 -B -m code_review_orchestrator compare --seleccion "$carpeta/mi-pareja.json" \
  --repo "$carpeta/demo/repo.git" --format markdown
```

En `select`, las rutas de `--anterior` y `--posterior` pueden ser absolutas o
relativas a la carpeta del JSON de inventario. Al guardar, la CLI muestra
la ubicación, la base, el candidato, el estado, la selección y el total
de hallazgos de cada rol. Admite dos informes del mismo candidato y dos
ubicaciones con idéntica evidencia. En ese último caso lo indica
expresamente. Los roles los decide quien revisa.

El inventario puede proceder de una búsqueda incompleta (código **1**).
La pareja se puede guardar si ambas ubicaciones figuran una sola vez entre
las coincidencias y sus informes siguen disponibles. El plan conserva el
estado de la búsqueda. Un informe disponible con cero hallazgos sirve
para comparar. Un intento interrumpido, una selección desconocida o una
ubicación ausente de las filas verificadas impiden guardar esa pareja.
Si el JSON contiene filas contradictorias, por ejemplo una ubicación que
también figura como incidencia, regenera el inventario antes de elegir.

El selector devuelve **0** al guardar y **2** con el diagnóstico en stderr
si rechaza la entrada o el destino está ocupado. Elige un nombre libre en
una carpeta existente fuera de los dos informes. El selector lee el inventario
(hasta 32 MiB) y abre solo los dos directorios elegidos. El plan JSON de
versión 1 guarda las rutas absolutas, los metadatos comprobados y una huella por informe. El
lector calcula SHA-256 sobre los bytes de `resultado.json`, `materiales.json`
y `revisor/respuesta_original.json`. También cuenta `reserva.json` cuando
el registro acredita una invocación. Cambiar incluso espacios en esos
archivos altera la huella. Las instrucciones y el esquema quedan fuera.
Una segunda huella vincula las entradas con sus roles y el estado del
inventario. Estas comprobaciones detectan cambios respecto al plan guardado.
La autoría del plan requiere una garantía externa. Las huellas se fijan al
guardar la pareja. Un inventario anterior solo permite contrastar los
metadatos que contiene.

Puedes mover el plan e indicar su nueva ruta en `--seleccion`. La reapertura
lee los informes en las rutas absolutas guardadas y prescinde del inventario.
Para comprobarlo, copia solo el plan y vuelve a comparar desde la raíz del
controlador. Verás el mismo resumen Markdown.

```bash
mkdir "$carpeta/mis planes" &&
cp "$carpeta/mi-pareja.json" "$carpeta/mis planes/pareja.json" &&
python3 -B -m code_review_orchestrator compare --seleccion "$carpeta/mis planes/pareja.json" \
  --repo "$carpeta/demo/repo.git" --format markdown
```

Si trasladas los registros, repite el inventario con la nueva ruta en
`--root` y guarda otra pareja. Para practicar sin alterar los originales,
copia la colección de la demo y usa las rutas absolutas de la copia.
Con tu propia colección, toma esas rutas de `registros[].directorio` en el
nuevo inventario y elige qué informe va primero.

```bash
coleccion="$carpeta/copia de informes"
mkdir "$coleccion" &&
cp -R "$carpeta/demo/revisiones guardadas/." "$coleccion" &&
python3 -B -m code_review_orchestrator inventory --root "$coleccion" \
  --inventory --format json > "$carpeta/inventario nuevo.json" &&
python3 -B -m code_review_orchestrator select --inventario "$carpeta/inventario nuevo.json" \
  --anterior "$coleccion/older" --posterior "$coleccion/later" \
  --guardar "$carpeta/pareja nueva.json" &&
python3 -B -m code_review_orchestrator compare --seleccion "$carpeta/pareja nueva.json" \
  --repo "$carpeta/demo/repo.git" --format markdown
```

Si cambian los roles guardados o una huella, el comparador devuelve **2**,
explica el motivo en stderr y deja stdout vacío. Una reapertura válida
produce el mismo texto, JSON o Markdown que la comparación directa. Con
`--ci`, una novedad confirmada produce **1** y una incertidumbre o diferencia
de alcance produce **2** con el informe en stdout. La incertidumbre tiene
prioridad si se dan ambas condiciones. Inventariar y guardar la elección
funcionan sin Git. Al comparar commits distintos, indica con `--repo` dónde
están sus objetos locales para verificar la cobertura.

Para generar decisiones nuevas usa los directorios explícitos. Las decisiones
ya guardadas para esa pareja se pueden aplicar al reabrir el plan con
`--aplicar-decisiones decisiones.json --format markdown`.

## Comparar tus registros

Usa los directorios de salida de la revisión estática `review-diff`.
`--repo` apunta al repositorio cuyos commits aparecen en los materiales.

```bash
python3 -B -m code_review_orchestrator compare --repo . \
  --anterior runs/revision-1 --posterior runs/revision-2 --format json
```

El formato predeterminado es `text`. El JSON incluye estos grupos:

| Grupo | Lectura |
| --- | --- |
| `en_ambas` | Una pareja respaldada por la ruta, la línea y el mensaje. `motivos` enumera las pruebas usadas. |
| `solo_posterior` | Observación posterior sin pareja en un alcance comparable. |
| `no_observados_en_posterior` | El informe posterior completo no registró esa observación en un alcance comparable. |
| `indeterminados` | Falta evidencia del informe, el alcance, la ubicación o la identidad. Las alternativas usan el índice del informe opuesto. |

Que deje de observarse un hallazgo no acredita su corrección. `alcance`
identifica rutas y lados sin equivalente, además de criterios retirados o
añadidos. Si falta un informe completo, el estado es `incompleta` y su
recuento de hallazgos es `null`, distinto de un informe válido con cero
hallazgos. El comando devuelve 0 si leyó ambos informes completos y 2 ante
un informe incompleto o argumentos incorrectos.

Para pegar un resumen en una PR, añade `--format markdown` al comando de
comparación. La salida muestra los commits, los hallazgos nuevos, las dudas
pendientes y en qué revisión falta cobertura. Si aplicas decisiones
humanas, el resumen usa la clasificación efectiva.

```bash
python3 -B examples/compare_review_runs/demo.py --resumen-pr
```

Los informes sintéticos de la demo muestran un límite señalado solo en la
revisión posterior, una duda sobre la división con parámetros renombrados y
un archivo con espacios y Unicode que la revisión posterior dejó fuera de
alcance. Añade `--format json` a la demo para consultar las mismas entradas
en el resultado estructurado.

El comparador conserva los lados `base`, `candidato` y `snapshot`. Usa los
objetos de Git para verificar las rutas cuando cambian los commits. Sigue
renombres de blob idéntico inequívocos. Para un renombre con edición, Git debe
detectar la pareja y su comprobación aislada debe descartar otros orígenes y
destinos, incluidos los que quedan fuera de la selección. La línea citada
debe conservar el texto literal y una ubicación inequívoca. Para seguir un bloque entre archivos
que siguen seleccionados, exige una cita única entre los archivos revisados
en cada lado y corroboración de su contexto. Los nombres se comparan como
rutas Git literales, incluidos los espacios y Unicode. La comprobación de
contexto usa el AST en Python y las cabeceras léxicas de los bloques de llaves
en Java y C++. En Java, si la cita es `else { return saldo - 10; }` y se
invierte el `if` correspondiente, la pareja queda abierta con
`contexto_de_bloque_distinto`. La comparación toma en cuenta dónde aparece
la evidencia literal dentro de la línea. Si abarca varias sentencias, o
el mismo fragmento aparece varias veces, se comprueban los contextos
posibles. Un cambio en cualquiera de ellos impide confirmar la pareja.
Si el `if` de un `else` con llaves carece de bloque, la asociación queda
abierta con `contexto_de_bloque_no_confirmado`. El análisis es léxico.
Por ejemplo, la condición al final de un `do { … } while (condición);`
queda fuera de las cabeceras analizadas.

Las coincidencias automáticas comparan también `impacto` y `comprobacion`.
La normalización del texto conserva los literales entre comillas y las citas
de código, incluidos sus espacios internos. Si cambian la cita de código y
el mensaje a la vez, el comparador busca una sustitución de igual longitud
anclada a código sin cambios en una ruta y lado verificados. Si las dos
líneas conservan su estructura léxica al ignorar los nombres, esa misma
posición ofrece una alternativa indeterminada. El motivo es
`linea_y_mensaje_reescritos_en_mismo_tramo`. En Python se usa el tokenizador
del lenguaje, que distingue `//` de `/` e identifica `#` como comentario
fuera de un literal. Por ejemplo, pasar de `return total // cantidad` a
`return cache` cambia la operación. Sin una coincidencia de estructura o
sin un anclaje, los hallazgos pueden quedar como observaciones separadas.

## Resolver parejas indeterminadas

Genera una plantilla JSON para el par ordenado de revisiones. El comando
muestra la comparación automática y guarda la plantilla en un archivo nuevo.
Si el destino ya existe, conserva su contenido y devuelve 2.

```bash
python3 -B -m code_review_orchestrator compare --repo . \
  --anterior runs/revision-1 --posterior runs/revision-2 \
  --generar-decisiones decisiones.json
```

En la plantilla de versión 1, `hallazgos_indeterminados` incluye el impacto,
la cita literal, la comprobación propuesta, la ubicación y los motivos de
cada observación. En `decisiones`, cada fila vincula los identificadores
`anterior` y `posterior` y explica por qué el comparador propuso esa pareja.
Busca esos identificadores en el catálogo, consulta las citas y edita solo
`decision` y `justificacion` en la fila que quieras resolver. La plantilla
los genera con estos valores.

```json
{
  "decision": null,
  "justificacion": ""
}
```

Si las citas son `return a // b` y `return total // cantidad` y has comprobado
que el divisor solo cambió de nombre, puedes usar esta decisión.

```json
{
  "decision": "misma",
  "justificacion": "Las dos citas dividen por el mismo parámetro renombrado, sin validar que sea distinto de cero."
}
```

- `misma` confirma una pareja. Cada observación puede pertenecer a una sola
  pareja. Si otra observación tenía varias alternativas, conserva las que
  siguen disponibles.
- `distintas` descarta esa pareja. Por ejemplo, una cita puede señalar la
  división por cero y la otra el truncamiento de la parte fraccionaria.
  Si sigue habiendo otra pareja plausible, permanece pendiente. Cuando se
  agotan las alternativas y el alcance es comparable, una observación
  posterior sin pareja queda en `solo_posterior` y una observación anterior
  sin pareja queda en `no_observados_en_posterior`. Los criterios cambiados,
  el alcance sin equivalente, los objetos Git ausentes y los informes
  incompletos conservan su incertidumbre.
- `null` con una justificación vacía deja la decisión pendiente. Puedes
  resolver algunas parejas y guardar el resto para otra sesión.

Confirmar una corrección requiere comprobar que el defecto ya no se
reproduce. Por ejemplo, en el caso del divisor cero habría que verificar
cómo responde ahora el programa a esa entrada. El comparador clasifica los
hallazgos registrados y la plantilla solo recoge decisiones de identidad.

Aplica la plantilla editada al mismo par.

```bash
python3 -B -m code_review_orchestrator compare --repo . \
  --anterior runs/revision-1 --posterior runs/revision-2 \
  --aplicar-decisiones decisiones.json --format json --ci
```

El JSON muestra el resultado efectivo en los grupos habituales,
`automatico` contiene la comparación original y `decisiones_manuales`
recoge los veredictos aplicados, las observaciones, el motivo automático
y la justificación humana. En texto se muestran ambos resultados y las
decisiones. Los informes de entrada se conservan y se pueden volver a
comparar sin las opciones de decisiones.

La plantilla lleva una huella SHA-256 por revisión, calculada a partir de
los bytes de los artefactos que lee el comparador. Los identificadores de
hallazgo incluyen una huella de todos sus campos y un ordinal entre copias
idénticas de la misma revisión. Mover o copiar intactos los informes a
otra carpeta permite reabrirlos con las rutas nuevas. Invertir el par,
modificar un artefacto leído o reordenar hallazgos cambia la vinculación.
Conserva también los objetos Git necesarios para reconstruir las
alternativas. Una huella incorrecta, una referencia inválida, una
justificación vacía o un conflicto entre decisiones produce código 2 y
un diagnóstico en stderr. Se valida el archivo completo antes de emitir
un resultado efectivo.

La demo ejecuta el recorrido con informes sintéticos, muestra las dos
citas y la edición, y prueba la misma decisión con un informe diferente.
Puedes añadir `--output` con un directorio nuevo para conservar los archivos.

```bash
python3 -B examples/compare_review_runs/demo.py --decisiones
```

## Usar el resultado en CI

Añade `--ci` para comprobar el resultado efectivo si aportas un archivo con
`--aplicar-decisiones`, o la comparación automática en las demás ejecuciones.
Funciona en texto, JSON y Markdown. Incluye los directorios de ambos informes como
artefactos de entrada y conserva en el clon los commits que registraron.

| Código | Resultado con `--ci` |
| --- | --- |
| 0 | Ambos informes completos, alcance comparable y cero observaciones solo posteriores. |
| 1 | Alcance comparable y al menos una observación solo posterior. |
| 2 | Informe incompleto, argumento inválido, hallazgo indeterminado o alcance distinto. Incluye casos con objetos Git ausentes para la comparación. |

El código 2 tiene prioridad si también aparecen observaciones posteriores.
Consulta `indeterminados` y `alcance` para decidir qué evidencia falta. El
código 1 informa sobre las observaciones guardadas y requiere valoración humana.

## Seguir un hallazgo cuando cambia el alcance

```bash
python3 -B examples/compare_review_runs/demo.py --transitions
```

El revisor simulado genera tres revisiones sucesivas. En la primera se observa
el hallazgo en `report final.py`. En la segunda solo se selecciona
`helper.py`, aunque el otro archivo sigue en Git. En la tercera se vuelve a
seleccionar `report final.py`, con su cabecera nueva.

Entre la primera y la segunda, el hallazgo anterior queda indeterminado por
falta de alcance. Entre la segunda y la tercera, el hallazgo posterior
también queda indeterminado porque faltaba cobertura anterior. Al comparar
directamente la primera con la tercera, el hallazgo aparece en ambas y la
línea pasa de 2 a 3. Usa `--output` con un directorio nuevo para conservar
los tres registros y comparar cada par a mano.

## Seguir un historial de tres o más revisiones

El historial recibe los directorios en el orden que elijas. Para A, B y C
calcula A → B y B → C. Ejecuta `history` desde la raíz del controlador y
sustituye las rutas por las del clon con los commits y los tres registros.
Puedes indicar rutas absolutas aunque estén en ubicaciones distintas.

```bash
python3 -B -m code_review_orchestrator history --repo "/ruta/al/clon revisado" \
  "/ruta/a/informes/revisión A" "/ruta/a/informes/revisión B" "/ruta/a/informes/revisión C"
```

En texto, cada trayectoria muestra las observaciones, su ruta y línea, el
origen de cada enlace y su motivo. Las transiciones muestran los cambios de
criterios, las rutas sin cobertura equivalente y las decisiones aplicadas.
Una trayectoria puede comenzar o acabar en una revisión intermedia. Las
observaciones sin vínculo aparecen por separado con sus alternativas
pendientes, si las hay.

El historial solo encadena correspondencias confirmadas entre revisiones
vecinas. Si B no cubre un archivo observado en A y C, verás los dos extremos
y el hueco en B. La continuidad a través de B queda abierta. Para examinar
la semejanza de los extremos, ejecuta `python3 -m code_review_orchestrator compare` con A en
`--anterior` y C en `--posterior`. Esa comparación aporta evidencia sobre
los extremos del hueco. Una corrección o una reintroducción requiere
evidencia adicional.

El catálogo mantiene separadas todas las observaciones de una revisión
aunque compartan archivo, línea e impacto. Sus identificadores combinan
el puesto de la revisión, una huella de todos los campos del hallazgo y un
ordinal entre copias idénticas. Los índices visibles ayudan a localizar la
observación en el informe. Si todos sus campos son idénticos, se muestran
como indistinguibles. Una decisión por ordinal puede seguir apareciendo en
el resultado efectivo de la pareja. El historial la señala en
`decisiones_suspendidas` y mantiene las alternativas que quedarían abiertas
sin esa decisión, porque la evidencia guardada no distingue las copias.

### Aplicar decisiones por paso

Reutiliza el archivo que produce `python3 -m code_review_orchestrator compare --generar-decisiones`
para ese par ordenado. Indica el número del paso y el archivo. El paso 1
une R1 con R2 y el paso 2 une R2 con R3. Repite la opción para aportar más
archivos.

```bash
python3 -B -m code_review_orchestrator history --repo "/ruta/al/clon revisado" \
  --format json --decisiones 1 decisiones-a-b.json \
  "/ruta/a/informes/revisión A" "/ruta/a/informes/revisión B" "/ruta/a/informes/revisión C"
```

En JSON, `version` vale 1. `revisiones` contiene las huellas de los informes
y el catálogo de observaciones. `transiciones` contiene el resultado por
pareja, con `automatico` dentro del resultado cuando se aplican decisiones.
`trayectorias` usa referencias al catálogo, con el origen y los motivos
de cada enlace. El recuento incluye una sola vez cada observación de una
revisión intermedia. El orden, las huellas y el contenido de los informes
determinan la salida. Mover intactos los archivos y volver a indicar sus
rutas conserva el JSON.

El historial devuelve 0 cuando pudo generar el recorrido, incluso si hay
dudas, novedades o un registro de ejecución fallida o interrumpida. En
ese último caso, el recuento de hallazgos de la revisión es `null`. Un
informe válido sin observaciones tiene recuento 0. Un informe malformado,
un argumento inválido o un archivo de decisiones rechazado produce código
2 y un diagnóstico en stderr, sin historial en stdout. Esta entrada ofrece
un recorrido para inspección. Los códigos de `--ci` pertenecen a la CLI
de dos revisiones.

### Demo del historial

```bash
python3 -B examples/compare_review_runs/demo.py --historial
```

La demo guarda tres informes con un revisor simulado local. Busca
`Trayectoria 1 · R1 → R2 → R3`. El mismo hallazgo pasa de la línea 2 a la 3
y luego se sigue por un renombre verificado por Git. En ambos pasos
aparece `Sin cobertura equivalente en R2` para `totales trimestrales.py`.
Ese otro hallazgo se muestra en R1 y R3 como dos trayectorias separadas.
Puedes añadir `--output` con un directorio nuevo para conservar los informes
o `--format json` para inspeccionar las referencias del catálogo.
