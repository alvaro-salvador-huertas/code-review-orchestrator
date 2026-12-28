"""Instala desde objetos Git locales. La propia copia incluye la orden de retirada."""

import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


DESKTOP = "code_review_orchestrator/desktop"
ENTRY = "applications/org.cro.ReviewDesktop.desktop"
MANIFEST = "installed.json"
SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
FILES = (
    "cro", "LICENSE", "tools/install_desktop.py", "evals/compare_review_runs/fixtures.py",
    "case_config.py", "case_evidence.py", "evaluate_reviewer.py", "evaluate_review_diff.py", "process_environment.py",
    "repair_case.py", "review_case.py", "run_case.py", "code_review_orchestrator/__init__.py",
    *(f"code_review_orchestrator/diff_review/{name}.py"
      for name in ("__init__", "guided", "question", "review_diff", "reviewer_configuration", "timeout_diagnostics")),
    *(f"{DESKTOP}/{name}.py" for name in ("__init__", "window", "widgets", "style", "reader", "session", "review", "report",
                                        "git_state", "question", "checkout_demo")),
    f"{DESKTOP}/mark.png", f"{DESKTOP}/mark.svg",
)


def sources(repo, sha):
    def git(*args):
        env = dict(PATH=os.defpath, HOME=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")
        return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=repo,
                                       env=env, timeout=15, stdin=subprocess.DEVNULL)

    if Path(os.fsdecode(git("rev-parse", "--show-toplevel").removesuffix(b"\n"))) != repo.resolve():
        raise ValueError("Ejecuta el instalador desde un clon Git de CRO.")
    if not SHA.fullmatch(sha) or git("rev-parse", "--verify", sha + "^{commit}").strip() != sha.encode():
        raise ValueError("Se necesita el SHA completo del commit local de CRO.")
    files = {}
    for record in git("ls-tree", "-z", sha, "--", *FILES).split(b"\0")[:-1]:
        fields, name = record.split(b"\t", 1)
        mode, kind, oid = fields.split()
        if kind == b"blob" and mode in (b"100644", b"100755"):
            files[name.decode()] = git("cat-file", "blob", oid)
    if files.keys() != set(FILES):
        raise ValueError("La revisión no contiene todos los archivos regulares necesarios.")
    return files


def desktop_entry(python, root):
    def escape(value):
        if not str(value).isprintable():
            raise ValueError("La ruta contiene caracteres de control.")
        return str(value).replace("\\", "\\\\")

    def argument(path):
        # Exec: citar primero el argumento y después escapar el valor de la clave.
        quoted = "".join("\\" + c if c in '\\"$`' else c for c in str(path))
        return '"' + escape(quoted).replace("%", "%%") + '"'

    # GIO comprueba el ejecutable antes de interpretar el código de campo %%.
    if not python.is_absolute() or any(c in str(python) for c in "%="):
        raise ValueError("Usa una ruta absoluta del entorno virtual sin % ni =.")
    return f"""[Desktop Entry]
Type=Application
Name=Code Review Orchestrator
Comment=Inspecciona cambios de Git en local
Keywords=CRO;Git;Código;Diff;
Categories=Development;
Exec={argument(python)} -EsB {argument(root / "cro")} gui
Icon={escape(root / DESKTOP / "mark.png")}
Terminal=false
StartupWMClass=cro-gui
""".encode()


def manifest(sha, files, entry):
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    return json.dumps({"commit": sha, "files": hashes, ENTRY: hashlib.sha256(entry).hexdigest()},
                      sort_keys=True, indent=2).encode() + b"\n"


def clean(root, paths):
    for path in paths:
        path.unlink()
    dirs = {d for name in FILES for d in (root / name).parents if d.is_relative_to(root)}
    for directory in sorted(dirs, reverse=True):
        try:
            directory.rmdir()
        except OSError as exc:
            if exc.errno not in (errno.ENOENT, errno.ENOTEMPTY):
                raise


def install(repo, sha, python):
    files = sources(repo, sha)
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    if not data.is_absolute():
        raise ValueError("XDG_DATA_HOME debe ser absoluto.")
    data = data.resolve()
    root = data / "cro-desktop" / sha
    launcher = data / ENTRY
    entry = desktop_entry(python, root)
    for folder in (root.parent, launcher.parent):
        if folder.is_symlink():
            raise ValueError(f"No se admiten enlaces en el destino: {folder}")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    created = []
    root.mkdir(mode=0o700)
    try:
        files[MANIFEST] = manifest(sha, files, entry)
        for name, content in files.items():
            path = root / name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with path.open("xb") as stream:
                created.append(path)
                os.fchmod(stream.fileno(), 0o600)
                stream.write(content)
        (root / "cro").chmod(0o700)
        with tempfile.NamedTemporaryFile(dir=launcher.parent) as temp:
            temp.write(entry)
            temp.flush()
            os.link(temp.name, launcher)  # Publicación exclusiva, incluso frente a enlaces rotos.
    except BaseException:
        clean(root, created)
        raise
    return root, launcher


def remove(root):
    # Nunca tomar rutas del manifiesto. Verificar toda la instalación antes de borrar.
    if not SHA.fullmatch(root.name) or root.parent.name != "cro-desktop":
        raise ValueError("Ejecuta remove desde el instalador de la copia instalada.")
    launcher = root.parent.parent / ENTRY

    def read(path):
        if path.resolve(strict=True) != path or not path.is_file():
            raise ValueError(f"Archivo no regular o enlace: {path}")
        return path.read_bytes()

    files = {name: read(root / name) for name in FILES}
    if read(root / MANIFEST) != manifest(root.name, files, read(launcher)):
        raise ValueError("La instalación o la entrada de menú cambió. Se conserva todo.")
    launcher.unlink()
    clean(root, [root / name for name in (*FILES, MANIFEST)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    commands.add_parser("install").add_argument("commit")
    commands.add_parser("remove")
    args = parser.parse_args()
    root = Path(__file__).absolute().parents[1]
    try:
        if args.command == "remove":
            remove(root)
        else:
            if sys.prefix == sys.base_prefix:
                raise ValueError("Usa el Python del entorno virtual con PySide6.")
            from PySide6 import QtWidgets
            print(*install(root, args.commit, Path(sys.executable)), sep="\n")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, ImportError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
