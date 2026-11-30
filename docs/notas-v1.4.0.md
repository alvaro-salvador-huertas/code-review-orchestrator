# Notas propuestas para v1.4.0

```bash
python3 -B review_diff.py --repo . --from-preview vista-pr.json
```

Ejecuta el comando desde la raíz del orquestador con una vista guardada mediante
`--pr-url`. El ejemplo usa los objetos Git del repositorio actual. Si la PR
pertenece a otro proyecto, indica la ruta de su clon completo en `--repo`.
En v1.3.0 había que extraer y ejecutar la lista `comando_vista_previa` del JSON.
Ahora la CLI lee la vista directamente e ignora esa lista.
[Cómo generar la vista de una PR](revision-diff.md#vista-previa-de-una-pull-request-de-github)

## De la inspección al informe

La CLI comprueba en Git local los commits de la rama base y del candidato,
recalcula su ancestro común y lo coteja con el guardado. A partir de ese ancestro
y del candidato reconstruye los textos y el diff de los archivos seleccionados.
Compara los materiales, las instrucciones y el esquema de respuesta con la vista
guardada. La inspección muestra lo que recibiría el revisor, hace cero llamadas
al revisor y no crea ningún registro.

Hace falta un clon completo porque un historial truncado puede ocultar un camino
entre los commits. Git podría entonces elegir un ancestro más antiguo y presentar
como modificado un archivo ajeno al diff de la PR. Si el clon es superficial,
falta un objeto necesario o hay una discrepancia, la CLI devuelve código 2 antes
de crear la salida o llamar al revisor. La repetición usa Git local sin consultar
GitHub ni descargar objetos.

Revisa el código, los criterios y la selección del revisor guardados en el JSON.
Para autorizar el envío, añade `--invoke-model` y elige un directorio de salida
nuevo. La CLI vuelve a comprobar la vista y conserva las opciones explícitas de
modelo, proveedor y esfuerzo de razonamiento.

```bash
python3 -B review_diff.py --repo . --from-preview vista-pr.json --invoke-model --output revision-47
```

## Qué se comprobó

- **Revisor simulado.** En un clon completo, el simulador recibió los mismos
  materiales, instrucciones y esquema que se habían inspeccionado. Al cambiar
  solo la base de la rama en la vista, tanto el clon completo como el superficial
  de profundidad 4 devolvieron código 2, sin crear el destino ni ejecutar las
  comprobaciones previas del revisor. Pasaron las 40 pruebas enfocadas. [PR #47](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/47)
- **CI de la PR #47.** La suite ordinaria tuvo 920 pruebas correctas, 13 omitidas
  y 0 fallidas. El job de integración real de Podman rootless ejecutó esos 13
  casos por separado, con 13 correctos, 0 omitidos y 0 fallidos. [Suite ordinaria](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/46392141425/job/141756961018) · [Integración real de Podman](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/46392141425/job/141756960661)
- **CI de `main` tras la fusión.** En el commit `231009961a2725907176224291d9a8066cdeca31`
  la suite ordinaria volvió a dar 920 correctas, 13 omitidas y 0 fallidas. El job
  de Podman quedó omitido en el push a `main` porque se ejecuta en pull requests.
  [Ejecución de main](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/actions/runs/46393970558)

Esta propuesta cubre los cambios desde la última versión estable hasta la fusión
de la PR #47. La PR #46 actualizó el README tras publicar v1.3.0.
[Release v1.3.0](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/releases/tag/v1.3.0) · [PR #46](https://github.com/alvaro-salvador-huertas/code-review-orchestrator/pull/46)
