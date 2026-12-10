# v1.7.0 — Encuentra, compara y sigue hallazgos entre revisiones guardadas

[English](release-notes-v1.7.0.md) · **Español**

**Propuesta de versión.** El código está integrado en `main`. La [última versión estable publicada es v1.6.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases/tag/v1.6.0).

Tienes dos informes del mismo archivo. Uno registra cero hallazgos y el otro señala un problema. ¿Cuál corresponde al cambio posterior? Puedes localizar ambos informes, elegir el orden y guardar la pareja para repetir la comparación. Prueba el recorrido desde la raíz de un clon de `main` con Python 3.12 y Git.

```bash
python3 -B examples/compare_review_runs/demo.py --seleccion
```

La demo usa datos sintéticos. El inventario muestra `later` antes que `older`. El plan asigna `older` al rol anterior y al reabrirlo el Markdown recoge un hallazgo solo posterior en `src/informe final.py`. Funciona sin credenciales, modelos, Podman ni conexión.

## Encuentra y guarda los informes

Si conoces el SHA completo del candidato, utiliza `find_review_runs.py --root COLECCIÓN --candidate SHA`. Para explorar sin SHA, cambia `--candidate SHA` por `--inventory`. Puedes combinar `--selected-path 'src/informe final.py'` y `--status informe_disponible`. La ruta debe figurar exactamente en la selección archivada. Una mención en un mensaje carece de ese valor. Las instantáneas identificadas quedan fuera del inventario de diffs.

Cada fila representa un directorio. Puede ser una copia y dos revisiones del mismo candidato pueden cubrir archivos diferentes. El inventario se ordena por ubicación. Con código **0** la consulta está completa dentro de los límites de reconocimiento, incluso si devuelve cero filas. Con **1** puedes utilizar las coincidencias verificadas. `incidencias` identifica problemas de lectura, reconocimiento o recorrido y `sin_clasificar` cuenta las ubicaciones cuya selección desconocida impide resolver un filtro de ruta. En un informe disponible, cero es un recuento conocido. Un intento interrumpido puede conservar el candidato y tener `hallazgos: null`.

Guarda el inventario con `--format json`. En `select_review_runs.py` indica `--inventario`, las dos ubicaciones como `--anterior` y `--posterior`, y una ruta libre con `--guardar`. Puedes elegir dos informes disponibles de una búsqueda parcial y el plan conserva esa procedencia. Reabre con `compare_review_runs.py --seleccion PLAN --repo REPOSITORIO`. También puedes comparar directamente con `--anterior` y `--posterior`. [Ejemplo completo con una colección sintética](../README.es.md#guarda-tu-propia-pareja)

El plan v1 guarda rutas absolutas y verifica la identidad al reabrir. La huella cubre los bytes de `resultado.json`, `materiales.json`, `revisor/respuesta_original.json` y, cuando se acredita una invocación, `reserva.json`. Una segunda huella vincula las entradas a los roles y al estado del inventario. Puedes trasladar el plan. Si trasladas un informe, vuelve a elegirlo en su ubicación actual. Un cambio en los artefactos cubiertos invalida la elección. La autoría del plan requiere garantías externas. [Contrato y límites de las huellas](comparar-revisiones.md#guardar-una-pareja-del-inventario-y-repetir-la-comparación)

## Interpreta lo que cambió

| Grupo del comparador | Qué puedes concluir |
|---|---|
| `en_ambas` | Hay evidencia que vincula una observación anterior con otra posterior. Consulta los motivos de la pareja. |
| `solo_posterior` | El informe posterior contiene una observación sin pareja en un alcance comparable. |
| `no_observados_en_posterior` | El informe posterior dejó de registrar la observación en un alcance comparable. Confirmar una corrección exige comprobar el comportamiento. |
| `indeterminados` | La evidencia disponible deja dudas sobre la identidad, el informe o la cobertura. Consulta también `alcance` para saber qué archivos o criterios cambiaron. |

Para preparar el resumen de una PR, añade `--format markdown` a la comparación. Revisa stdout antes de copiarlo a GitHub. Por defecto, el comparador devuelve **0** al leer dos informes completos, incluso si hay un hallazgo solo posterior. Un informe incompleto o una entrada inválida devuelve **2**. Con `--ci`, **0** significa que el alcance es comparable y no hay novedades ni incertidumbre, **1** indica una observación solo posterior y **2** da prioridad a la incertidumbre o al alcance distinto. Un resultado válido con incertidumbre incluye el informe. Un plan rechazado también devuelve **2**, con stdout vacío y el motivo en stderr. [Salida Markdown y CI](comparar-revisiones.md#usar-el-resultado-en-ci)

## Resuelve una duda y sigue su trayectoria

Si dos observaciones podrían corresponder al mismo problema, genera una plantilla con `--generar-decisiones` y los dos directorios explícitos. Lee las citas y justifica `misma` o `distintas`. Aplica el archivo con `--aplicar-decisiones` al mismo par ordenado. El resultado efectivo incorpora la decisión, el JSON conserva la comparación automática y los informes originales siguen disponibles. Una decisión sobre identidad deja vigentes los límites de cobertura. [Recorrido de decisiones](comparar-revisiones.md#resolver-parejas-indeterminadas)

Para tres o más informes, pasa los directorios a `compare_review_history.py` en el orden que quieres estudiar. El historial une observaciones confirmadas entre revisiones vecinas y admite decisiones por paso. Si la revisión intermedia omitió un archivo, muestra el hueco y mantiene separados los extremos. Puedes comparar esos extremos por separado. [Ejemplo de historial](comparar-revisiones.md#seguir-un-historial-de-tres-o-más-revisiones)

## Compatibilidad y alcance

El recorrido añade herramientas de lectura de registros y ficheros opcionales para guardar elecciones y decisiones. Los formatos admitidos de revisiones de diff v1 y v2 se pueden consultar sin migración. La selección de archivos también admite más nombres Unicode, como `cálculo.py`, conservando la ruta literal que usa Git. Un registro reconocible que ha perdido archivos o contiene identidades contradictorias puede producir una incidencia. Si de un registro solo queda un `resultado.json` de más de 131.072 bytes, el nombre compartido con otros flujos resulta insuficiente para reconocerlo. Para verificar la cobertura entre commits distintos, conserva los objetos Git locales. La comparación analiza observaciones guardadas. Medir si el defecto persiste requiere una comprobación independiente. [Límites de reconocimiento](comparar-revisiones.md#qué-ubicaciones-entran-en-la-búsqueda)

## Cambios integrados

La [comparación offline (#65)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/65) proporciona la base para las [decisiones humanas (#66)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/66), el [historial (#67)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/67) y el [resumen Markdown (#68)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/68). La [búsqueda por candidato (#69)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/69), el [inventario por selección y estado (#70)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/70) y la [selección reproducible (#71)](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/71) completan el recorrido desde una colección de informes.
