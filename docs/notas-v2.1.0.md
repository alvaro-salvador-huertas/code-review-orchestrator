# v2.1.0 — Comprueba el alcance y las vistas guardadas antes de compartir código

[English](release-notes-v2.1.0.md) · **Español**

¿Qué cambios quedarían fuera de la revisión? ¿Qué código compartirías? Dos comprobaciones locales te ayudan a decidir si continuar.

- **Explicar las exclusiones** ([#85](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/85)). Añade `--explain-exclusions` a una comparación local con `review-diff --list-files`. El JSON muestra qué rutas pasan el filtro de metadatos y el primer motivo aplicable a cada exclusión. Para una propuesta guardada, usa `plan-pr-review inspect --repo REPO --from-proposal PROPUESTA --explain-exclusions`. Un plan cerrado distingue la selección de las demás rutas elegibles. Si hay una pregunta pendiente, la selección se desconoce.
- **Leer una vista guardada** ([#84](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/84)). Con `review-diff --repo REPO --from-preview VISTA --format text` puedes validar la comparación con Git local y leer la configuración solicitada, los criterios, los parches, las versiones completas seleccionadas, las instrucciones y el esquema de respuesta. La inspección no ejecuta el código candidato ni las pruebas, no llama a modelos ni crea un registro de revisión.

## Prueba local

Usa Bash, `mktemp`, Python 3.12 y Git desde la raíz de esta copia. Necesitas los commits de la [PR #25](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/25). Si descargaste los archivos sin `.git`, sigue en la raíz de la extracción y sustituye cada `--repo .` por `--repo "$REPO"`, con `REPO` apuntando a un clon del proyecto con el historial necesario. No necesitas credenciales.

Hasta los nombres de archivo pueden ser privados. Consulta el inventario antes de elegir.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . \
  --base 8e6415f117d1056f560801574297890d5ead9e17 \
  --candidate 9318c5b02c20daa7362194f40a2e4c2ee36ce38d \
  --list-files --explain-exclusions
```

Busca `booking_batch.py` en `elegibles_por_metadatos`. Guarda una vista con tres criterios y ábrela en local. Mantén privado el directorio temporal.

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

**Detente en la vista previa.** Busca el aviso de `Privacidad` y comprueba el parche y las dos versiones completas, incluidas las líneas sin cambios. `Vista previa validada localmente · sin dictamen` confirma la validación de los materiales. Aún no hay dictamen. Conserva el JSON de `--save-preview`. Al redirigir la salida puedes perder la procedencia necesaria para reabrir la vista.

## Cuándo detenerse

¿Clasifica la [PR #85](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/85) correctamente los archivos demasiado grandes y muestra el motivo junto a la ruta correspondiente? Consulta el cambio con ambos commits disponibles en local.

```bash
python3 -B -m code_review_orchestrator review-diff --repo . \
  --base 24c230bb9637148434007f11ad311ef5c3af1d4e \
  --candidate bd19da268e10f4b8ed9d4d4e80bef305a6ae06b3 \
  --list-files --explain-exclusions
```

De cinco rutas modificadas solo es elegible `plan_pr_review.py`. El estado `sin_propuesta` indica que el listado no contiene una selección propuesta. Podrías examinar cómo presenta el inspector el resultado. El clasificador de `review_diff.py` y los dos archivos de pruebas superan el límite de tamaño. La guía Markdown tiene una extensión no admitida. Detente o acota la pregunta a la presentación del resultado. Quedaría pendiente comprobar la clasificación.

## Actualización desde v2.0.0

- Mantén la CLI unificada. No necesitas nuevas dependencias de ejecución ni migrar datos. En [v2.0.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/blob/v2.0.0/docs/revision-diff.md) usa `--list-files --reviewable-only` y reabre sin `--format` para leer el JSON. Ambas operaciones siguen disponibles. Han cambiado las ayudas y los mensajes de uso.
- Al reabrir, `--format json` pide explícitamente la salida predeterminada. Los dos formatos explícitos sirven solo para inspeccionar. Omitir el formato por sí solo sigue mostrando la vista. Para autorizar una revisión aparte hay que omitir el formato y usar conjuntamente `--invoke-model` y `--output` con un directorio nuevo. La llamada requiere Codex CLI autenticada, acceso al servicio y permiso para compartir los materiales. La planificación requiere autorización propia.
- Conserva los informes originales, los objetos Git y la configuración local necesaria del proveedor. La validación local no acredita el estado actual de GitHub ni los parámetros efectivos del modelo. Conserva el controlador original para las campañas de evaluación que comprueban huellas de fuentes congeladas.
- Usa UTF-8 para el JSON con explicaciones. Si el nombre Git no se puede decodificar como UTF-8, `ruta` vale `null` y `ruta_bytes_hex` conserva todos los bytes.

La elegibilidad se determina por metadatos. Preparar la vista comprueba además el contenido y el presupuesto conjunto. La [guía de revisión estática](revision-diff.md) detalla los límites vigentes de tres archivos seleccionados por revisión (incluidas las altas y bajas), 24 KiB por versión y 160 KiB de materiales serializados. Se mantienen las extensiones `.py`, `.java`, `.cpp`, `.h` y `.hpp`.

## Investigación, documentación y CI

- La [PR #80](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/80) actualizó ambas portadas tras v2.0.0. Consulta la [tabla de migración](../CONTRIBUTING.md#migrating-root-scripts) si usas los scripts antiguos.
- La [PR #81](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/81) añadió una [evaluación sin conexión](../evals/review_scope/README.md) con predicciones sintéticas congeladas. En el contraste principal, tanto la cobertura voraz como la fusión por turnos recuperaron el conjunto completo en 2 de 48 casos que requerían tres rutas. La selección de archivos del producto sigue igual.
- La [PR #82](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/82) amplió de diez a doce minutos el límite del job ordinario de CI. Aumenta el margen para terminar. Las pruebas siguen siendo secuenciales. La [PR #83](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/83) documenta [por qué se descartaron los prototipos más rápidos en local](engineering/test-suite-performance/README.md).

En [`348cb0e` de main](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/50299264647), la suite ordinaria descubrió 1.100 pruebas. Pasaron 1.087 y se omitieron 13 integraciones opcionales. Esas mismas 13 pasaron en el job independiente de Podman rootless de la [PR #85](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/50280212094) sobre el mismo árbol. Esta evidencia corresponde a ese árbol. Los candidatos documentales y las versiones posteriores requieren su propia validación.
