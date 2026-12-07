# Comparar dos revisiones guardadas

Desde la raíz de un clon, con Python 3.12 y Git, ejecuta la demo:

```bash
python3 -B examples/compare_review_runs/demo.py
```

El revisor simulado guarda dos informes en un repositorio temporal. Entre
revisiones se añade una cabecera a `report final.py`. Verás una coincidencia
del hallazgo de la línea 2 con el de la línea 3. Se muestran la ruta, el
contexto literal y la coincidencia del mensaje que respaldan el emparejamiento.
La demo usa Git local y funciona sin red, credenciales, modelos ni Podman.

## Comparar tus registros

Usa los directorios de salida de la revisión estática `review_diff.py`.
`--repo` apunta al repositorio cuyos commits aparecen en los materiales.

```bash
python3 -B compare_review_runs.py --repo . \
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
python3 -B compare_review_runs.py --repo . \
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
python3 -B compare_review_runs.py --repo . \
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
Funciona en texto y JSON. Incluye los directorios de ambos informes como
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
