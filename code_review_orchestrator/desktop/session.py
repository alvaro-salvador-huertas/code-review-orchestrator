"""Preparación, guardado y reapertura de vistas locales sin depender de Qt."""

from dataclasses import dataclass
import os
from pathlib import Path
import stat
import subprocess
from typing import Literal

from ..diff_review import guided, review_diff as diff
from ..diff_review.guided import criterion_valid
from ..diff_review.review_diff import _literal as display


@dataclass(frozen=True, repr=False)
class Session:
    repo: Path | None
    scope: dict | None
    base: str
    candidate: str
    origin: Literal["local", "demo", "history"] = "local"
    data: bytes | None = None
    materials: dict | None = None
    text: str = ""
    demo_title: str = ""
    identity: os.stat_result | None = None
    git_directory: os.stat_result | None = None
    branch: bytes = b""
    provenance: str = "Comparación fijada al abrir"


def git_directory(repo, query=None):
    if query is None:
        raw = diff.git(repo, diff.local_git_inspection_environment(), "rev-parse", "--absolute-git-dir")
    else:
        raw = query("rev-parse", "--absolute-git-dir")
    return Path(os.fsdecode(raw.removesuffix(b"\n"))).stat()


def same_project(source, query=None):
    return (os.path.samestat(source.identity, source.repo.stat())
            and os.path.samestat(source.git_directory, git_directory(source.repo, query)))


def inspect(repo: Path) -> Session:
    repo = repo.resolve(strict=True)
    identity = repo.stat()
    base, head = guided.last_change(repo)
    directory = git_directory(repo)
    branch = diff.git(repo, diff.local_git_inspection_environment(), "symbolic-ref", "-q", "HEAD",
                      empty_status=1).strip()
    scope = diff.explain_local_files(repo, base, head, merge_base=False)
    result = Session(repo, scope, base, head, identity=identity, git_directory=directory, branch=branch)
    if not same_project(result):
        raise ValueError("La carpeta ha cambiado durante la inspección.")
    return result


def latest(source):
    result = inspect(source.repo)
    if not same_project(source):
        raise ValueError("La carpeta ha cambiado. Abre el proyecto de nuevo.")
    return result


def _validated(checked, *, origin, repo, scope=None, data=None, source=None, demo_title=""):
    preview, _, local, pr = checked
    materials = preview["materiales"]
    if origin == "demo":
        provenance = "Ejemplo sintético"
    elif origin == "local":
        provenance = "Comparación fijada al abrir"
    elif pr is not None:
        provenance = "PR de GitHub guardada"
    elif "ancestro_comun" in local:
        provenance = "Diff local desde ancestro común"
    else:
        provenance = "Diff local entre puntas"
    return Session(repo, scope, materials["commit_base"], materials["commit_candidato"],
                   origin=origin, data=data, materials=materials, text=diff.preview_text(*checked),
                   identity=source.identity if source else None,
                   git_directory=source.git_directory if source else None,
                   branch=source.branch if source else b"",
                   provenance=provenance, demo_title=demo_title)


def prepare(session: Session, paths: list[str], criterion: str) -> Session:
    if session.origin != "local" or session.repo is None or session.scope is None:
        raise ValueError("Elige un repositorio para preparar una vista nueva.")
    if not criterion_valid(criterion):
        raise ValueError("Escribe un criterio de 1 a 500 caracteres visibles.")
    eligible = {entry["ruta"] for entry in session.scope["elegibles_por_metadatos"]}
    if not eligible.issuperset(paths):
        raise ValueError("Elige solo archivos del inventario de elegibles.")
    if not same_project(session):
        raise ValueError("La carpeta ha cambiado. Abre el proyecto de nuevo.")
    data, checked = guided.validated(session.repo, session.scope, paths, criterion.strip(" "))
    return _validated(checked, origin="local", repo=session.repo, scope=session.scope,
                      data=data, source=session)


def demo() -> Session:
    scope, checked = guided.demo_preview()
    return _validated(checked, origin="demo", repo=None, scope=scope, demo_title="Demo del subtotal")


def checkout_demo():
    from .checkout_demo import TITLE, preview

    scope, checked = preview()
    return _validated(checked, origin="demo", repo=None, scope=scope, demo_title=TITLE)


def require_root(repo: Path) -> None:
    """Verificar la carpeta ya resuelta sin depender de HEAD ni del historial actual."""
    environment = diff.local_git_inspection_environment()
    message = "Elige la raíz del repositorio Git que contiene los commits guardados."
    try:
        bare = diff.git(repo, environment, "rev-parse", "--is-bare-repository")
        flag = "--absolute-git-dir" if bare == b"true\n" else "--show-toplevel"
        root = diff.git(repo, environment, "rev-parse", flag).removesuffix(b"\n")
    except diff.GitQueryError as exc:
        raise ValueError(message) from exc
    if not root or Path(os.fsdecode(root)).resolve(strict=True) != repo:
        raise ValueError(message)


def reopen(repo: Path, json_path: Path) -> Session:
    repo = repo.resolve(strict=True)
    require_root(repo)
    # Una sola lectura del descriptor comprobado. No bloquear al elegir una tubería.
    before = json_path.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise ValueError("Elige el archivo JSON original, sin enlaces.")
    fd = os.open(json_path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if not os.path.samestat(before, os.fstat(fd)):
            raise ValueError("El archivo ha cambiado. Vuelve a elegir la vista.")
        content = stream.read()
    try:
        checked = diff.validate_preview_bytes(repo, content)
    except (ValueError, RecursionError) as exc:
        # El diagnóstico del analizador podría incluir claves del JSON sin validar.
        raise ValueError("No se pudo validar la vista. Elige el JSON original y una carpeta "
                         "que contenga los commits guardados.") from exc
    # El documento original puede contener campos adicionales, incluso órdenes.
    # Solo se conserva la reconstrucción y su procedencia. No hay inventario histórico.
    return _validated(checked, origin="history", repo=repo)


def save(session: Session) -> Path:
    if session.origin != "local" or session.repo is None or session.data is None:
        raise ValueError("Prepara una vista local antes de guardarla.")
    return guided.save_private(session.repo, session.data)


def error_message(exc: Exception) -> str:
    """Mensajes para texto plano. No exponer órdenes, trazas ni datos del sistema."""
    if isinstance(exc, FileNotFoundError) and exc.filename == "git":
        return "Git no está disponible. Instala Git para inspeccionar repositorios."
    if isinstance(exc, UnicodeError):
        return "El contenido no es texto UTF-8 válido. Elige otros archivos."
    if isinstance(exc, (diff.GitQueryError, subprocess.SubprocessError)):
        return "Falló la consulta local. Comprueba la carpeta y el historial de Git."
    if isinstance(exc, ValueError):
        return display(str(exc))
    if isinstance(exc, OSError):
        return "No se pudo acceder al archivo o la carpeta. Comprueba la ubicación y los permisos."
    return "No se pudo completar la operación. Vuelve a elegir el proyecto."
