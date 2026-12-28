"""Una autorización de escritorio para una vista validada. Sin Qt ni otra vía de IA."""

from dataclasses import dataclass, field
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from threading import Lock
from typing import Literal
from uuid import uuid4

from case_evidence import parse_json, read_regular, require
from evaluate_review_diff import read_record
from ..diff_review import review_diff as diff, reviewer_configuration as config
from .session import Session, criterion_valid, require_root, same_project


_REJECTED = ("No se pudo verificar la vista. Comprueba la raíz del proyecto y los dos commits, "
             "vuelve a preparar la selección y comprueba los SHA antes de autorizar.")
_INVALID = (OSError, ValueError, LookupError, TypeError, RuntimeError, subprocess.SubprocessError)


@dataclass(frozen=True, repr=False)
class Attempt:
    session: Session
    data: bytes
    scope: bytes
    identity: os.stat_result
    paths: tuple[str, ...]
    criterion: str
    id: str = field(default_factory=lambda: uuid4().hex)
    _used: Lock = field(default_factory=Lock)

    @property
    def requested(self) -> dict:
        return config.requested(_selection(self.data))


@dataclass(frozen=True, repr=False)
class Outcome:
    status: Literal["available", "technical", "rejected", "timeout", "interrupted"]
    message: str = ""
    summary: str = ""
    findings: list[dict] = field(default_factory=list)
    record: Path | None = None
    requested: dict = field(default_factory=dict)
    sent: list[str] = field(default_factory=list)
    effective: dict = field(default_factory=dict)


def _selection(data):
    document = parse_json(data)
    if "seleccion_revisor" in document:
        return config.validate_frozen(document["seleccion_revisor"])
    return config.selection()


def freeze(session: Session) -> Attempt:
    """Vincular la confirmación a lo visible, sin consultar Git ni iniciar procesos."""
    if (session.origin != "local" or session.repo is None or session.data is None
            or session.scope is None or session.materials is None):
        raise ValueError("Prepara una vista nueva del proyecto y comprueba ambos SHA.")
    try:
        require(os.path.samestat(session.repo.stat(), session.identity), _REJECTED)
        selected = _selection(session.data)
        local = {"base": session.base, "candidato": session.candidate}
        materials = session.materials
        expected = diff.local_preview_document(materials, local)
        if config.options(selected):
            expected["seleccion_revisor"] = config.frozen_document(selected)
        paths = tuple(expected["diff_local"]["archivos"])
        criterion, = materials["criterios"]
        eligible = {entry["ruta"] for entry in session.scope["elegibles_por_metadatos"]}
        require(session.scope["diff_local"] == local and eligible.issuperset(paths)
                and criterion_valid(criterion) and diff.json_bytes(expected) == session.data
                and diff.preview_text(expected, selected, local, None) == session.text, _REJECTED)
        return Attempt(session, session.data, diff.json_bytes(session.scope),
                       session.identity, paths, criterion)
    except _INVALID:
        raise ValueError(_REJECTED) from None


def _rebuild(attempt):
    view = attempt.session
    repo = view.repo
    require(os.path.samestat(repo.stat(), attempt.identity), _REJECTED)
    require(same_project(view), _REJECTED)
    require_root(repo)
    preview, selected, local, pr = diff.validate_preview_bytes(repo, attempt.data)
    scope = diff.explain_local_files(repo, view.base, view.candidate, merge_base=False)
    require(pr is None and local is not None and view.data == attempt.data
            and diff.json_bytes(preview["materiales"]) == diff.json_bytes(view.materials)
            and diff.json_bytes(scope) == attempt.scope == diff.json_bytes(view.scope), _REJECTED)
    return preview, selected


def _personal_group():
    # Ubuntu crea un grupo homónimo privado. NVM puede instalar con umask 002.
    if sys.platform.startswith("linux"):
        import grp
        import pwd
        try:
            user = pwd.getpwuid(os.getuid())
            group = grp.getgrgid(user.pw_gid)
            if (group.gr_name == user.pw_name and set(group.gr_mem) <= {user.pw_name}
                    and all(u.pw_uid == user.pw_uid or u.pw_gid != group.gr_gid for u in pwd.getpwall())):
                return group.gr_gid
        except (KeyError, OSError):
            pass
    return None


def _trusted(path: Path, repo: Path, personal_group) -> bool:
    """No buscar herramientas en la copia de trabajo ni en carpetas compartidas."""
    if (not path.is_absolute() or ".." in path.parts or os.pathsep in str(path)
            or not str(path).isprintable() or path.is_relative_to(repo)):
        return False
    try:
        target = path.resolve(strict=True)
        if target.is_relative_to(repo) or os.pathsep in str(target) or not str(target).isprintable():
            return False
        owners = (os.getuid(), Path("/").stat().st_uid)
        for part in (target, *target.parents):
            info = part.stat()
            if info.st_uid not in owners:
                return False
            if part != target and info.st_mode & stat.S_ISVTX:
                continue
            if info.st_mode & 0o002 or (info.st_mode & 0o020 and info.st_gid != personal_group):
                return False
        return True
    except (OSError, RuntimeError, ValueError):
        return False


def _directories():
    return [Path(p) for p in os.get_exec_path() if p]


def locate(repo: Path, selected: Path | None = None) -> Path | None:
    """El selector conserva el nombre codex, también si enlaza a un script de npm."""
    group = _personal_group()

    def valid(path):
        return (path.name == "codex" and _trusted(path, repo, group)
                and _trusted(path.parent, repo, group) and path.is_file() and os.access(path, os.X_OK))

    if selected is not None:
        return selected if valid(selected) else None
    for directory in (*_directories(), Path.home() / ".local/bin"):
        path = directory / "codex"
        if valid(path):
            return path
    nvm = Path.home() / ".nvm/versions/node"
    if _trusted(nvm, repo, group):
        installed = [p for p in nvm.glob("*/bin/codex") if valid(p)]
        if len(installed) == 1:
            return installed[0]
    return None


def _command(repo, executable):
    # npm usa /usr/bin/env node. El bin elegido debe funcionar también desde GNOME.
    directories = []
    group = _personal_group()
    for path in (executable.parent, *_directories()):
        if not _trusted(path, repo, group) or not path.is_dir():
            continue
        node = path / "node"
        if node.exists() and not _trusted(node, repo, group):
            continue
        directories.append(str(path.resolve(strict=True)))
    target = executable.resolve(strict=True)
    require(directories and _trusted(target, repo, group), "No hay una ruta de ejecución segura.")
    return str(target), os.pathsep.join(dict.fromkeys(directories))


def _outcome(result, record, preview, selected):
    require(read_regular(record / "resultado.json") == diff.json_bytes(result),
            "Registro incoherente.")
    agent = result.get("revisor") or {}
    state = agent.get("estado")
    trace = result["configuracion_revisor"]
    details = dict(record=record, requested=trace["solicitada"], sent=trace["argumentos_cli"],
                   effective={k: trace["efectiva"][k] for k in trace["solicitada"]})
    if result["estado"] == "informe_disponible":
        response = read_record(record, preview, "real", selected=selected)
        return Outcome("available", summary=response["resumen"], findings=response["hallazgos"], **details)
    if result["estado"] == "interrumpida" or state == "interrumpida" or agent.get("codigo_salida") == 130:
        return Outcome("interrupted", "Revisión interrumpida. El envío puede haber comenzado.", **details)
    if state == "tiempo_agotado":
        return Outcome("timeout", "Se agotó el tiempo de Codex. El envío puede haber comenzado. "
                       "Comprueba la conexión y el servicio.", **details)
    if state == "cli_incompatible":
        message = "La versión de Codex CLI es incompatible. Actualízala antes de volver a autorizar."
    elif state in ("cli_no_disponible", "ausente", "error_inicio"):
        message = "No se pudo iniciar Codex CLI. Comprueba la instalación, sus dependencias y permisos."
    elif state == "finalizada" and agent.get("codigo_salida") == 0:
        message = "No se pudo validar la respuesta con los materiales de esta vista."
    else:
        message = ("Codex no completó la revisión. Comprueba tu sesión de Codex CLI, el proveedor "
                   "configurado y la conexión antes de volver a autorizar.")
    return Outcome("technical", message, **details)


def execute(attempt: Attempt, executable: Path | None) -> Outcome:
    """Consumir el intento incluso si falla antes de invocar. Solo en el hilo de trabajo."""
    if not attempt._used.acquire(blocking=False):
        return Outcome("rejected", "Intento ya utilizado. Cada revisión requiere una autorización nueva.")
    repo = attempt.session.repo
    try:
        preview, selected = _rebuild(attempt)
    except _INVALID:
        return Outcome("rejected", _REJECTED)
    try:
        diff.validate_codex_provider(selected["provider"])
    except ValueError:
        return Outcome("rejected", "Configura el proveedor elegido en Codex CLI antes de volver a autorizar.",
                       requested=attempt.requested)
    record = None
    try:
        if executable is None or locate(repo, executable) is None:
            return Outcome("technical", "Localiza una instalación de Codex CLI de confianza fuera del proyecto.",
                           requested=attempt.requested)
        command = _command(repo, executable)
        home = Path.home().resolve(strict=True)
        installation = Path(__file__).resolve().parents[2]
        if (home.is_relative_to(repo) or home.is_relative_to(installation)
                or Path(tempfile.gettempdir()).resolve().is_relative_to(repo)):
            return Outcome("rejected", "La carpeta personal y la temporal deben estar fuera del proyecto "
                           "y la carpeta personal fuera de la instalación.")
        parent = Path(tempfile.mkdtemp(prefix="cro-revision-", dir=home))
        record = parent / "registro"
        result = diff.run_review(preview["materiales"], record, codex=command,
                                 **config.invocation_options(selected))
        return _outcome(result, record, preview, selected)
    except KeyboardInterrupt:
        return Outcome("interrupted", "Revisión interrumpida. El envío puede haber comenzado.", record=record)
    except _INVALID:
        return Outcome("technical", "No se pudo crear o validar el registro privado. Comprueba el espacio "
                       "disponible, los permisos y tu instalación de Codex CLI.",
                       record=record if record and record.is_dir() else None)


def example(session: Session) -> Outcome:
    if session.origin != "demo" or session.repo is not None or not session.materials:
        raise ValueError("Este ejemplo solo está disponible en la demo.")
    from . import checkout_demo

    if session.demo_title == checkout_demo.TITLE:
        response = checkout_demo.response(session.materials)
    else:
        response = _subtotal(session.materials)
    return Outcome("available", "Ejemplo simulado · sin IA · sin envío",
                   response["resumen"], response["hallazgos"])


def _subtotal(materials):
    return diff.validate_response(diff.json_bytes({
        "resumen": "El subtotal inicial pasa de 1 a 0. La selección no muestra cómo se usa después.",
        "hallazgos": [{
            "archivo": "src/informe final.py", "lado": "candidato", "linea": 1,
            "evidencia": "subtotal = 0",
            "impacto": "Sin importes adicionales, el subtotal sería una unidad menor que antes.",
            "comprobacion": "Compara el resultado sin importes y confirma qué valor inicial se espera.",
        }],
    }), materials)
