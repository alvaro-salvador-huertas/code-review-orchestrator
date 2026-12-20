# Credenciales y entorno de los procesos

Para el flujo actual, consulta las políticas de [evaluación](#política-de-evaluación)
y de [Codex](#política-de-codex). La búsqueda de credenciales y los resultados
de validación que se conservan aquí son históricos.

Revisión local del **17 de octubre de 2026**, en la rama
`eval/inspect-json-primer-intento`, con cambios pendientes conservados. No hubo
commit, push, llamadas reales al modelo ni acceso a archivos personales de
autenticación. Complementa la [revisión de publicación anterior](revision-publicacion.md).

## Búsqueda de credenciales

Se examinó el contenido completo de los archivos del árbol de trabajo destinados
a Git, incluidas las modificaciones y los archivos nuevos no ignorados; también
las versiones del índice, con independencia del árbol de trabajo. El índice
contiene 50 archivos y no tiene cambios preparados. La comprobación final incluye
60 archivos de trabajo: los 57 iniciales y los tres nuevos de este hito.

Se recorrieron los 12 commits alcanzables desde las referencias locales, sus
mensajes y metadatos, y 74 versiones distintas de archivos (pares ruta/blob).
De las 20 referencias locales, cinco apuntan directamente a árboles; se
examinaron también sus 11 versiones adicionales: **85 versiones en total**.
El clon no es superficial. No se contactó con remotos ni con servicios para
comprobar claves. El análisis de nombres incluyó rutas sensibles históricas,
aunque actualmente estén ignoradas.

Los patrones buscan cabeceras de claves privadas, prefijos reconocibles de
tokens, JWT, asignaciones de contraseñas y secretos con y sin comillas,
cabeceras de autorización y URL con credenciales. Las coincidencias solo se
presentan por categoría y ubicación. Se distinguen de hashes Git/SHA-256,
identificadores de ejecución, nombres de variables y datos sintéticos de pruebas.

**No se detectaron credenciales probables con esos patrones**, ni rutas sensibles
versionadas entre los materiales examinados. Esto incluye `runs/`, `.env*`,
`.aws/`, `.codex/`, `.agents/`, archivos de autenticación y claves privadas.
Las exclusiones actuales de Git siguen vigentes; no se añadieron registros.

Sí hay datos personales, conservados sin reproducir sus valores:

| Categoría | Ubicación |
| --- | --- |
| Ruta personal | `evals/resultados-multicaso-2026-10-15.md:257`, en trabajo, índice e historial |
| Correo de atribución | Metadatos de `5c7950d`, `0663d48`, `9bec532`, `8663f12`, `7a3d99e`, `7be0229`, `40db2dc`, `c75adca`, `deb475b`, `1af27a3`, `cc97b0b`, `a017eda` |

Hay 19 líneas de correo de atribución no `noreply` en esos commits. No son
credenciales; publicar el historial y el informe expondría esos datos. No se
reescribió ni eliminó evidencia.

Esta búsqueda no certifica ausencia absoluta de secretos. No cubre referencias
remotas no disponibles localmente, reflogs u objetos inalcanzables, archivos
personales ignorados, secretos ofuscados/codificados o formatos que no reconozcan
los patrones. Los registros privados no se publican ni se vuelcan para buscar
secretos: su comprobación aquí es de integridad, por hashes y metadatos.

## Política de evaluación

El controlador conserva su entorno en el anfitrión.
[`process_environment.py`](../process_environment.py) crea un diccionario
nuevo para los procesos hijos sin modificar `os.environ`.
La tabla describe **solo la política `evaluation`**, la opción
predeterminada de [`run_process()`](../repair_case.py). La usan, por ejemplo,
las consultas Git de `repair_project.py`, `review_project.py` y
`evaluate_reviewer.py`.

| Variables | Procedencia y motivo |
| --- | --- |
| `PATH` | Directorio del intérprete activo más `os.defpath`; permite Python y utilidades del sistema sin heredar directorios del PATH del usuario. |
| `LANG`, `LC_ALL`, `TZ` | Valores fijos `C.UTF-8` y `UTC`, para texto Unicode y resultados independientes de la zona del padre. |
| `PYTHONNOUSERSITE`, `PYTHONDONTWRITEBYTECODE`, `PYTHONUTF8`, `PYTHONIOENCODING` | Valores fijados por el controlador: desactivar paquetes del usuario y cachés, activar UTF-8. No se heredan otras opciones Python. |
| `HOME`, `USERPROFILE` | Directorio personal nuevo y vacío para cada entorno. |
| `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_CACHE_HOME`, `XDG_STATE_HOME`, `XDG_RUNTIME_DIR`, `APPDATA`, `LOCALAPPDATA` | Directorios temporales nuevos para configuración, datos y cachés; evitan usar las ubicaciones personales por defecto. |
| `TMPDIR`, `TMP`, `TEMP` | Directorio temporal propio para los hijos. Se elimina al salir, también tras timeout o error. |
| `GIT_CONFIG_NOSYSTEM`, `GIT_CONFIG_GLOBAL`, `GIT_TERMINAL_PROMPT` | Desactivar configuración Git global/de sistema y solicitudes interactivas; las consultas de procedencia usan también este entorno. |
| `SystemRoot`, `WINDIR` | Solo en Windows se toman del padre para localizar componentes del sistema. La validación realizada es en Linux. |

Con `evaluation` se excluyen claves de servicios, variables de acceso a
sockets SSH, configuración de credenciales, `PYTHONPATH`, `PYTHONHOME`,
`PYTHONUSERBASE`, `LD_*`, `DYLD_*`, `NODE_OPTIONS`, `BASH_ENV`, las opciones
Git del padre y las demás variables ajenas a la lista. Los hijos sin un
`env` propio heredan este entorno reducido.

En el [evaluador aislado](aislamiento-evaluador-python.md#controles-y-materiales),
`run_isolated` lanza el cliente local de Podman con la política `podman`.
El cliente recupera del anfitrión `HOME`, `XDG_RUNTIME_DIR` y `XDG_DATA_HOME`
si existen. Dentro del contenedor sin red, la sonda reconstruye el entorno
del intérprete antes de ejecutar el inventario dinámico o las pruebas.
La etiqueta `evaluation` del registro, por sí sola, no acredita aislamiento.

Un auxiliar puede definir otro entorno para sus hijos. El
[evaluador de inspect-json](../evals/tareas_reales/inspect_json/evaluar.py)
inicia las consultas con `PATH` vacío, `HOME` y `TMPDIR` del caso sintético
y valores fijos para `PYTHONDONTWRITEBYTECODE`, `PYTHONIOENCODING` y `LC_ALL`.
Con `--unified-cli` añade `PYTHONPATH` con el directorio del proyecto y
`PYTHONSAFEPATH=1`. [Invocar directamente el evaluador](aislamiento-evaluador-python.md#puntos-de-entrada-fuera-del-aislamiento)
puede ejecutar código del proyecto en el anfitrión.

## Política de Codex

Las consultas de versión y ayuda y las invocaciones del desarrollador y del
revisor usan `env_policy="codex"`. Esta política añade a los valores básicos
las siguientes variables del padre cuando están definidas.

- `PATH`, para encontrar la CLI instalada por el usuario.
- `HOME`, `USERPROFILE`, `CODEX_HOME`, `XDG_CONFIG_HOME`, `XDG_DATA_HOME`,
  `XDG_CACHE_HOME`, `XDG_STATE_HOME`, `APPDATA` y `LOCALAPPDATA`, para localizar
  la configuración y autenticación ya existentes.
- `DBUS_SESSION_BUS_ADDRESS` y `XDG_RUNTIME_DIR`, para el acceso al servicio de
  credenciales del usuario cuando se utilice.
- `TMPDIR`, `TMP`, `TEMP`, para los temporales de la CLI.
- `OPENAI_API_KEY`, `CODEX_API_KEY`, `OPENAI_ORG_ID`, `OPENAI_PROJECT_ID`, para
  autenticación y selección de organización/proyecto cuando estén definidos.

No se heredan variables por prefijo ni credenciales de AWS, GitHub, bases de datos
u otros servicios. Un proveedor personalizado que necesite otra variable requiere
una ampliación deliberada de la lista; no existe un paso genérico de todo el
entorno. Tampoco se heredan opciones de carga de Python, Node o bibliotecas.

El controlador registra `politica_entorno` sin volcar el entorno del usuario
ni copiar los valores de autenticación en comandos o prompts. La evaluación
posterior reconstruye su propio entorno aunque el controlador haya utilizado
credenciales para lanzar Codex.

## Validación y límites

En la revisión de octubre, una sonda comprobó el entorno de seis variables
de las consultas de `inspect-json`. El evaluador conservó su identidad
respecto de la reevaluación histórica y el archivo del runner de proyectos
permaneció intacto.

Se añadieron nueve métodos en
[`tests/test_process_environment.py`](../tests/test_process_environment.py).
Usan valores ficticios, hijos y nietos Python, candidatos sintéticos y una CLI
simulada para los tres puntos de invocación de Codex. Comprueban variables
ausentes, Unicode, temporales, ausencia de carga desde `PYTHONPATH`/site del
usuario, ausencia de valores ficticios en registros, limpieza y separación de
las dos políticas. Las fixtures de CLI existentes copian el nuevo módulo.

Ejecuciones reales de comprobación, sin modelos:

1. Suite específica: 9 métodos, 8 correctos y 1 fallido, código 1. La sonda del
   inspector creaba un temporal; el evaluador detectó correctamente el cambio
   de mtime. Se corrigió solo la sonda para que no escribiese.
2. Regresión completa, una vez: 204 métodos en 67,753 s; 203 correctos y 1 fallo,
   código 1, sin errores ni omisiones. Los nueve métodos nuevos pasaron. El
   fallo restante era la expectativa antigua de un mock que no admitía el nuevo
   argumento `env`; sus aserciones de timeout y salidas sí se cumplieron.
3. Tras actualizar esa expectativa, se repitió únicamente el método afectado:
   1 correcto en 0,003 s, código 0. No se presenta la suite completa anterior
   como una ejecución de código cero ni se ha vuelto a ejecutarla.

Los informes de estas comprobaciones permanecen fuera de Git en
`/tmp/process-environment-audit/`: `especificas/`, `regresion/` y
`timeout-corregido/`. El resumen redactado de búsqueda es `auditoria.json`.
Se verifican además diff, enlaces, exclusiones y preservación de los 22 registros
históricos mediante su inventario inicial. Contratos, referencias, evaluador,
inspector original y candidato de inspect-json permanecen intactos respecto
del inicio de este hito; la entrega sigue sin aplicarse.

Los registros congelados conservan sus implementaciones anteriores. En
particular, la base de inspect-json contiene lanzadores que heredaban el entorno;
no se retocan esas fuentes ni se atribuye esta protección a resultados pasados.
No se repitieron las evaluaciones históricas de inspect-json.

**El filtrado de variables tiene un alcance limitado.** Los permisos del
proceso y su aislamiento determinan el acceso a archivos, red y otros procesos.
El filtro no oculta secretos obtenidos por otra vía que un proceso decida imprimir.
Codex conserva acceso a su autenticación. El entorno de las herramientas que
abra depende de la CLI y de su sandbox.
