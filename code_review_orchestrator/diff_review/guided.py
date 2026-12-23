"""Inspección interactiva local. Sin rutas de ejecución ni de envío."""

import argparse
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

from . import review_diff as diff


HELP = """Inspecciona un cambio en local, sin enviar código ni ejecutar el proyecto.

  ./cro gui                   Abrir la interfaz gráfica opcional
  ./cro demo                  Ver un cambio de ejemplo
  ./cro demo --full           Leer los materiales completos del ejemplo
  ./cro preview ../proyecto   Examinar el último commit de tu repositorio

CLI avanzada: python3 -B -m code_review_orchestrator --help"""

REASONS = {
    "enlace_simbolico": "enlace simbólico",
    "submodulo": "submódulo",
    "tipo_no_admitido": "tipo no admitido",
    "solo_modo": "solo cambia el modo",
    "sin_cambio_de_contenido": "sin cambio de contenido",
    "ruta_demasiado_larga": f"ruta de más de {diff.MAX_PATH} caracteres",
    "extension_no_admitida": "extensión no admitida",
    "ruta_no_admitida": "nombre no admitido",
    "directorio_en_base": "directorio en la base",
    "directorio_en_candidato": "directorio en el candidato",
    "tamano_excesivo": f"supera {diff.MAX_FILE // 1024} KiB por versión",
}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, f"cro: {diff._literal(message)}\nConsulta ./cro --help para ver los ejemplos.\n")


def last_change(repo):
    env = diff.local_git_inspection_environment()

    def query(ref, message):
        try:
            oid = diff.git(repo, env, "rev-parse", "--verify", ref).decode("ascii").strip()
        except diff.GitQueryError as exc:
            raise ValueError(message) from exc
        if not diff.OID.fullmatch(oid):
            raise ValueError(message)
        return oid

    try:
        top = diff.git(repo, env, "rev-parse", "--show-toplevel").removesuffix(b"\n")
    except diff.GitQueryError as exc:
        raise ValueError("Indica la raíz de un repositorio Git con copia de trabajo.") from exc
    if not top or Path(os.fsdecode(top)).resolve(strict=True) != repo:
        raise ValueError("La carpeta no es la raíz de su repositorio Git. Indica la raíz exacta.")
    head = query("HEAD^{commit}", "Falta un HEAD válido. Elige un repositorio con dos commits.")
    base = query(head + "^1", "Primer padre no disponible. Comprueba si es el primer commit "
                              "o si falta historial en la copia local.")
    return base, head


def inventory(scope, *, show_all):
    print(f"Cambios: {scope['total_cambiadas']} · Elegibles por metadatos: "
          f"{scope['total_elegibles_por_metadatos']} · Excluidos: {scope['total_excluidas']}")
    if not scope["total_cambiadas"]:
        print("No hay diferencias entre los dos árboles.")
        return
    limit = None if show_all else 6
    eligible = scope["elegibles_por_metadatos"]
    excluded = scope["excluidas"]
    for number, item in enumerate(eligible[:limit], 1):
        print(f"  {number}. {diff._literal(item['ruta'])} ({item['estado']})")
    if excluded:
        print("Fuera de la selección · primer motivo")
        for item in excluded[:limit]:
            name = diff._literal(item["ruta"]) if item["ruta"] is not None else "hex: " + item["ruta_bytes_hex"]
            print(f"  × {name} · {REASONS[item['motivo']]}")
    hidden = scope["total_cambiadas"] - len(eligible[:limit]) - len(excluded[:limit])
    if hidden:
        print(f"Faltan {hidden} rutas por mostrar. Añade --all a la orden para verlas.")
    if not eligible:
        print("Ningún archivo pasa el filtro. Detente o consulta las fuentes por otra vía.")


def choose(scope):
    files = scope["elegibles_por_metadatos"]
    prompt = ("Enter para elegir el archivo 1" if len(files) == 1
              else "Elige de 1 a 3 números separados por espacios")
    while True:
        answer = input(prompt + " · v ver todo · s salir > ").strip().lower()
        if answer == "s":
            return []
        if answer == "v":
            inventory(scope, show_all=True)
            continue
        if not answer and len(files) == 1:
            return [files[0]["ruta"]]
        parts = answer.split()
        if (1 <= len(parts) <= 3 and all(p.isascii() and p.isdecimal() and
                                        len(p) <= len(str(len(files))) for p in parts)):
            numbers = [int(p) for p in parts]
            if len(set(numbers)) == len(parts) and all(1 <= n <= len(files) for n in numbers):
                return [files[n - 1]["ruta"] for n in numbers]
        print("Indica de 1 a 3 números distintos de la lista de elegibles.")


def criterion_valid(text):
    text = text.strip(" ")
    return 1 <= len(text) <= 500 and text.isprintable()


def ask_criterion():
    print("Ejemplo: ¿Se conserva el cálculo del total cuando hay un descuento?")
    while True:
        text = input("Criterio · s salir > ").strip(" ")
        if text.lower() == "s":
            return None
        if criterion_valid(text):
            return text
        print("Escribe un criterio de 1 a 500 caracteres visibles.")


def validated(repo, scope, paths, criterion):
    local = scope["diff_local"]
    materials = diff.prepare(repo, local["base"], local["candidato"], paths, [criterion])
    data = diff.json_bytes(diff.local_preview_document(materials, local))
    return data, diff.validate_preview_bytes(repo, data)


def excerpt(patch):
    # Saltar solo las dos cabeceras. Una línea de código puede comenzar por +++.
    changes = [line for line in patch.split("\n")[2:] if line.startswith(("+", "-"))]
    if not changes:
        print("  | Sin líneas modificadas. Consulta el detalle del archivo vacío.")
    # Una sustitución larga no debe mostrar solo las bajas. Conservar el orden.
    removed = sum(line.startswith("-") for line in changes)
    added = len(changes) - removed
    available = {"-": 6 - min(3, added), "+": 6 - min(3, removed)}
    for line in changes:
        if not available[line[0]]:
            continue
        available[line[0]] -= 1
        text = diff._literal(line)
        print("  | " + (text if len(text) <= 74 else text[:61] + " … [recorte]"))
    if len(changes) > 6:
        print(f"  … {len(changes) - 6} líneas de cambio más en el detalle.")


def summary(scope, preview):
    materials = preview["materiales"]
    selected = materials["archivos"]
    left = scope["total_elegibles_por_metadatos"] - len(selected)
    excluded = scope["total_excluidas"]
    print(f"Selección: {len(selected)} · Elegibles sin seleccionar: {left} · Excluidos: {excluded}")
    print("Criterio · " + diff._literal(materials["criterios"][0]))
    for item in selected:
        print("\nExtracto del parche · " + diff._literal(item["archivo"]))
        excerpt(item["diff"])
    print("\nVista validada en local · sin envío, ejecución ni dictamen.")
    print("Incluye versiones completas de los archivos seleccionados y el parche.")
    if left or excluded:
        print("Contexto parcial. Si falta evidencia, detente o acota la pregunta.")
    else:
        print("Comprueba si estos archivos bastan para responder al criterio.")


def demo_preview():
    from evals.compare_review_runs.fixtures import git_fixture

    with tempfile.TemporaryDirectory(prefix="cro-demo-") as directory:
        repo = Path(directory) / "repo.git"
        name = "src/informe final.py"
        commits = git_fixture(repo, [({}, None), ({name: "subtotal = 1\n"}, 1),
                                     ({name: "subtotal = 0\n"}, 2)])
        scope = diff.explain_local_files(repo, commits[2], commits[3], merge_base=False)
        _, checked = validated(repo, scope, [name], "¿Cambia el valor inicial del subtotal?")
    return scope, checked


def demo(full):
    scope, checked = demo_preview()
    print("Ejemplo sintético · inspección local")
    inventory(scope, show_all=True)
    summary(scope, checked[0])
    if full:
        print(diff.preview_text(*checked), end="")
    else:
        print("Nada guardado. Para ver la vista completa: ./cro demo --full")


def save_private(repo, data):
    home = Path.home().resolve(strict=True)
    if home.is_relative_to(repo):
        raise ValueError("La carpeta personal está dentro del proyecto. Usa la CLI avanzada.")
    folder = Path(tempfile.mkdtemp(prefix="cro-vista-", dir=home))
    path = folder / "vista.json"
    try:
        diff.save_preview(path, data)
    except (OSError, ValueError, KeyboardInterrupt):
        # No borrar el destino si otro proceso llegó a escribir en él.
        if not any(folder.iterdir()):
            folder.rmdir()
        raise
    return path


def save(repo, data):
    path = save_private(repo, data)
    print("Vista privada guardada en " + diff._literal(str(path)))
    print("Conserva el JSON y ambos commits. Para reabrir desde la raíz de CRO:")
    if all(str(p).isprintable() for p in (repo, path)):
        print(shlex.join(["python3", "-B", "-m", "code_review_orchestrator", "review-diff",
                          "--repo", str(repo), "--from-preview", str(path), "--format", "text"]))
    else:
        print("Usa review-diff --repo RUTA --from-preview JSON --format text con las rutas originales.")


def preview(repo, show_all):
    if not repo.is_dir():
        raise ValueError("No se encuentra la carpeta del proyecto. Comprueba la ruta.")
    repo = repo.resolve(strict=True)
    base, head = last_change(repo)
    scope = diff.explain_local_files(repo, base, head, merge_base=False)
    print(f"Primer padre {base[:10]} → HEAD {head[:10]} · cambios sin confirmar fuera")
    print("Solo local. Los nombres y las versiones completas pueden ser privados.")
    inventory(scope, show_all=show_all)
    if not scope["total_elegibles_por_metadatos"]:
        return
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("Para elegir y leer el código, repite la orden en una terminal sin redirigir.")
        return

    paths = choose(scope)
    criterion = ask_criterion() if paths else None
    if not criterion:
        print("Cancelado sin guardar.")
        return
    data, checked = validated(repo, scope, paths, criterion)
    summary(scope, checked[0])
    while True:
        action = input("[d] Detalle · [g] Guardar JSON privado en tu carpeta personal · [s] Salir > ")
        action = action.strip().lower()
        if action == "d":
            print(diff.preview_text(*checked), end="")
        elif action == "g":
            save(repo, data)
            return
        elif action in ("", "s"):
            print("Fin de la inspección. Nada guardado.")
            return


def main(argv=None):
    parser = Parser(prog="cro", allow_abbrev=False, description=HELP,
                    formatter_class=argparse.RawDescriptionHelpFormatter)
    actions = parser.add_subparsers(dest="action")
    example = actions.add_parser("demo", allow_abbrev=False)
    example.add_argument("--full", action="store_true", help="Mostrar la vista validada completa")
    project = actions.add_parser("preview", allow_abbrev=False)
    project.add_argument("repo", type=Path, help="Raíz de un proyecto Git local")
    project.add_argument("--all", action="store_true", help="Mostrar todas las rutas")
    actions.add_parser("gui", allow_abbrev=False, description="Interfaz gráfica local opcional con PySide6")
    args = parser.parse_args(argv)
    try:
        if args.action == "gui":
            from ..desktop import main as gui
            return gui()
        if args.action == "demo":
            demo(args.full)
        elif args.action == "preview":
            preview(args.repo, args.all)
        else:
            print(HELP)
    except (EOFError, KeyboardInterrupt) as exc:
        print("\nInspección interrumpida.", file=sys.stderr)
        return 130 if isinstance(exc, KeyboardInterrupt) else 1
    except FileNotFoundError as exc:
        if exc.filename == "git":
            print("cro: Git no está disponible. Instala Git para usar esta orden.", file=sys.stderr)
        else:
            print("cro: falta un archivo. Comprueba las rutas y las fuentes de CRO.", file=sys.stderr)
        return 2
    except UnicodeDecodeError:
        print("cro: se requiere texto UTF-8. Revisa la selección antes de continuar.", file=sys.stderr)
        return 2
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print("cro: " + diff._literal(str(exc)), file=sys.stderr)
        print("Comprueba la ruta y Git, o repite con una selección más pequeña.", file=sys.stderr)
        return 2
    return 0
