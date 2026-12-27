"""Observación efímera. No aporta objetos, rutas ni criterios a una revisión."""

from dataclasses import dataclass
import os
from pathlib import Path
import selectors
import stat
import subprocess
import tempfile
import time

from ..diff_review import review_diff as diff
from .session import same_project


@dataclass(frozen=True)
class State:
    head: str = ""
    branch: bytes = b""
    known: bool = False
    staged: bool = False
    modified: bool = False
    untracked: bool = False

    def describe(self, candidate, branch=None):
        parts = []
        different = self.head and self.head != candidate
        if different:
            parts.append(f"HEAD distinto · {self.head[:10]}")
        if self.head and not self.branch:
            parts.append("HEAD separado")
        elif self.head and branch is not None and branch != self.branch:
            parts.append("Cambio de rama")
        changes = [name for flag, name in ((self.staged, "índice"), (self.modified, "ediciones"),
                                           (self.untracked, "archivos nuevos")) if flag]
        if changes:
            parts.append("Cambios sin commit fuera de la vista · " + ", ".join(changes))
        if not self.known:
            parts.append("Estado desconocido · no se pudo comprobar Git")
        elif not changes and not different:
            parts.insert(0, "HEAD coincide · sin cambios detectados (submódulos aparte)")
        tone = "bad" if not self.known else "warn" if different or changes else "soft"
        return "  ·  ".join(parts), tone


def _query(repo, env, deadline, *args, optional=False):
    """Acotar el conjunto del sondeo y la salida, incluso ante avisos de Git."""
    command = ["git", "--no-replace-objects", "-C", str(repo), *args]
    with subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as proc, selectors.DefaultSelector() as selector:
        try:
            selector.register(proc.stdout, selectors.EVENT_READ)
            selector.register(proc.stderr, selectors.EVENT_READ)
            data = bytearray()
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                for key, _ in selector.select(remaining):
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                    elif key.fileobj is proc.stderr or len(data) + len(chunk) > 4 * 1024 * 1024:
                        raise ValueError
                    else:
                        data.extend(chunk)
            code = proc.wait(timeout=max(0, deadline - time.monotonic()))
            if code and not (optional and code == 1 and not data):
                raise ValueError
            return bytes(data)
        finally:
            if proc.poll() is None:
                proc.kill()


def _read(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError
        return data


def _changes(repo, query, head):
    # No ejecutar status con la configuración del proyecto. Los filtros clean,
    # fsmonitor, hooks y cachés del índice pueden ejecutar procesos o escribir.
    if query("config", "--name-only", "--get-regexp",
             r"^(filter\.|core\.(attributesfile|excludesfile|autocrlf|ignorecase|sparsecheckout)$)",
             optional=True):
        raise ValueError

    # Solo trasladar el booleano efectivo, incluidas las excepciones del
    # worktree. Sin clave, Git compara el bit ejecutable por defecto.
    mode = query("config", "--type=bool", "--get", "core.fileMode", optional=True)
    if mode not in (b"", b"true\n", b"false\n"):
        raise ValueError
    file_mode = "core.fileMode=false" if mode == b"false\n" else "core.fileMode=true"

    def git_path(name):
        raw = query("rev-parse", "--path-format=absolute", "--git-path", name)
        return Path(os.fsdecode(raw.removesuffix(b"\n")))

    if Path(tempfile.gettempdir()).resolve().is_relative_to(repo) or git_path("info/attributes").exists():
        raise ValueError
    with tempfile.TemporaryDirectory(prefix="cro-status-") as directory:
        root = Path(directory)
        (root / "refs").mkdir()
        (root / "HEAD").write_text(head + "\n", encoding="ascii")
        if len(head) == 64:
            (root / "config").write_text("[core]\nrepositoryformatversion=1\n[extensions]\nobjectformat=sha256\n")
        index = git_path("index")
        before = index.stat()
        (root / "index").write_bytes(_read(index, 16 * 1024 * 1024))
        # Mantener la referencia temporal de Git para marcas de tiempo ambiguas.
        os.utime(root / "index", ns=(before.st_atime_ns, before.st_mtime_ns))
        exclude = git_path("info/exclude")
        if exclude.exists():
            (root / "info").mkdir()
            (root / "info/exclude").write_bytes(_read(exclude, 1024 * 1024))
        isolated = dict(GIT_DIR=str(root), GIT_WORK_TREE=str(repo),
                        GIT_OBJECT_DIRECTORY=str(git_path("objects")), GIT_ATTR_NOSYSTEM="1")
        controls = ("-c", file_mode, "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
                    "-c", "core.untrackedCache=false", "-c", "core.preloadindex=false")
        tracked = query(*controls, "ls-files", "-v", "-z", extra=isolated)
        if any(item[:1].islower() or item.startswith(b"S ") for item in tracked.split(b"\0")):
            raise ValueError
        raw = query(*controls, "status", "--porcelain=v1", "-z", "--no-renames",
                    "--ignore-submodules=all", "--untracked-files=normal", extra=isolated)
        after = index.stat()
        if not os.path.samestat(before, after) or before.st_mtime_ns != after.st_mtime_ns:
            raise ValueError
        staged = modified = untracked = False
        for item in raw.split(b"\0"):
            if item.startswith(b"?? "):
                untracked = True
            elif item:
                staged |= item[0:1] != b" "
                modified |= item[1:2] != b" "
        return staged, modified, untracked


def check(source):
    if source.origin != "local":
        return State()
    repo = source.repo
    env = diff.local_git_inspection_environment()
    deadline = time.monotonic() + 4

    def query(*args, optional=False, extra=None):
        return _query(repo, env if not extra else {**env, **extra}, deadline, *args, optional=optional)

    def reference():
        if not same_project(source, query):
            raise ValueError
        head = query("rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
        if not diff.OID.fullmatch(head):
            raise ValueError
        return head, query("symbolic-ref", "-q", "HEAD", optional=True).strip()

    errors = (OSError, ValueError, subprocess.SubprocessError)
    try:
        if query("rev-parse", "--show-toplevel") != os.fsencode(repo) + b"\n":
            return State()
        head, branch = reference()
        try:
            changes = _changes(repo, query, head)
        except errors:
            return State(head, branch)
        if reference() == (head, branch):
            return State(head, branch, True, *changes)
    except errors:
        pass
    return State()
