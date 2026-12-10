"""Compara dos informes guardados usando solo los registros y objetos Git locales."""

import argparse
import ast
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import cache, cached_property
import hashlib
from io import StringIO
import json
from keyword import iskeyword
from pathlib import Path
import re
import subprocess
import sys
import tokenize
import unicodedata

from case_evidence import digest, parse_json, require
from code_review_orchestrator.planning.continuation import regular_bytes, utf8
from code_review_orchestrator.diff_review import review_diff


SIDES = {"base": "commit_base", "candidato": "commit_candidato", "snapshot": "commit_snapshot"}
MODES = {b"100644", b"100755"}
BUCKETS = ("en_ambas", "solo_posterior", "no_observados_en_posterior", "indeterminados")
REVISIONS = ("anterior", "posterior")
REPORT_STATES = ("informe_disponible", "interrumpida", "fallo_tecnico")
MAX_RESULT_BYTES = 4 * review_diff.MAX_RESPONSE
DECISIONS_VERSION = 1
MAX_DECISIONS_FILE = 2 * 1024 * 1024
RENAME_LIMIT = 200
BRACED_TOKEN = re.compile(
    r'(?P<comment>//[^\n]*|/\*[\s\S]*?\*/)'
    r'|R"(?P<delimiter>[^\s()\\]{0,16})\([\s\S]*?\)(?P=delimiter)"'
    r'|"""[\s\S]*?"""|"(?:\\[\s\S]|[^"\\])*"'
    r"|'(?:\\[\s\S]|[^'\\])*'|\w+|[^\s]"
)
QUOTED_MESSAGE = re.compile(
    r'(?<!`)(?P<ticks>`+)(?!`)[\s\S]*?(?<!`)(?P=ticks)(?!`)'
    r'|"(?:\\.|[^"\\])*"|(?<!\w)\'(?:\\.|[^\'\\])*\'(?!\w)|“[^”]*”|‘[^’]*’'
)
PYTHON_MULTILINE_STRING = re.compile(r"""'''|"{3}|\\\r?\n|\b(?:fr?|rf|tr?|rt)['"]""", re.IGNORECASE)
UNKNOWN_BLOCK = -1


@dataclass
class Review:
    state: str
    error: str | None = None
    materials: dict | None = None
    findings: list | None = None
    provenance: str | None = None
    artifacts: dict = field(default_factory=dict)
    incomplete_detail: str | None = None

    @cached_property
    def fingerprint(self):
        return digest(review_diff.json_bytes(self.artifacts))

    @cached_property
    def files(self):
        return {entry["archivo"]: entry for entry in self.materials["archivos"]}

    @cached_property
    def commits(self):
        return {side: self.materials[key] for side, key in SIDES.items() if key in self.materials}

    def summary(self):
        out = {"estado": self.state, "detalle": self.error, "hallazgos": None}
        if self.findings is not None:
            out.update(hallazgos=len(self.findings), commits=self.commits,
                       archivos=list(self.files), criterios=self.materials["criterios"],
                       procedencia_simulada=self.provenance)
        return out


def valid_path(value):
    utf8(value, 240, "ruta", nonblank=True)
    require(not value.startswith("/") and "\\" not in value and
            all(part not in ("", ".", "..") for part in value.split("/")) and
            not any(unicodedata.category(char).startswith("C") for char in value),
            "Ruta de material inválida")


def validate_materials(materials):
    require(isinstance(materials, dict) and type(materials.get("version")) is int
            and materials["version"] == 1 and materials.get("pruebas_ejecutadas") is False,
            "Formato de materiales desconocido")
    snapshot = materials.get("modo") == "snapshot"
    sides = ("snapshot",) if snapshot else ("base", "candidato")
    require(set(materials) == {"version", "archivos", "criterios", "pruebas_ejecutadas",
                               *(SIDES[side] for side in sides), *({"modo"} if snapshot else set())},
            "Campos de materiales inválidos")
    for side in sides:
        commit = materials[SIDES[side]]
        require(isinstance(commit, str) and review_diff.OID.fullmatch(commit), "Commit de material inválido")
    if not snapshot:
        require(materials["commit_base"] != materials["commit_candidato"], "Diff con commits iguales")
    criteria = materials["criterios"]
    require(isinstance(criteria, list) and 1 <= len(criteria) <= 5, "Criterios inválidos")
    for criterion in criteria:
        utf8(criterion, 500, "criterio", nonblank=True)
    files = materials["archivos"]
    require(isinstance(files, list) and 1 <= len(files) <= 3, "Archivos de materiales inválidos")
    paths = set()
    for file in files:
        expected = {"archivo", "snapshot"} if snapshot else {"archivo", "base", "candidato", "diff"}
        require(isinstance(file, dict) and set(file) == expected, "Entrada de archivo inválida")
        path = file["archivo"]
        valid_path(path)
        require(path not in paths, "Archivo duplicado en materiales")
        paths.add(path)
        require(any(file[side] is not None for side in sides), "Archivo sin texto en ningún lado")
        for side in sides:
            source = file[side]
            if source is None:
                continue
            require(isinstance(source, dict) and set(source) == {"blob", "sha256", "texto"}
                    and isinstance(source["texto"], str), "Fuente de material inválida")
            raw = source["texto"].encode("utf-8")
            require(len(raw) <= review_diff.MAX_FILE and b"\0" not in raw and digest(raw) == source["sha256"],
                    "Texto de material inválido o SHA-256 discordante")
            algorithm = "sha1" if len(materials[SIDES[side]]) == 40 else "sha256"
            blob = hashlib.new(algorithm, f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()
            require(source["blob"] == blob, "Identidad de blob discordante con el texto")
        if not snapshot:
            require(file["diff"] == review_diff.source_diff(path, file["base"], file["candidato"]),
                    "Diff discordante con los textos")


class ReviewArchive:
    """Lectura acotada de una ubicación y huellas de los artefactos consultados."""

    def __init__(self, directory):
        self.directory = directory
        self.artifacts = {}

    def read(self, name, limit):
        raw = regular_bytes(self.directory / name, limit)
        self.artifacts[name] = digest(raw)
        return raw

    @cached_property
    def result(self):
        return parse_json(self.read("resultado.json", MAX_RESULT_BYTES))

    @cached_property
    def materials(self):
        data = parse_json(self.read("materiales.json", review_diff.MAX_MATERIALS))
        validate_materials(data)
        return data

    def verified_local_commits(self, *, has_materials):
        """Contrastar la identidad opcional del intento con los materiales archivados."""
        if "diff_local" not in self.result:
            return None
        metadata = self.result["diff_local"]
        review_diff.validate_local_metadata(metadata)
        commits = review_diff.local_comparison(metadata)
        require(commits[0] != commits[1], "Diff con commits iguales")
        if has_materials:
            data = self.materials
            require(data.get("modo") != "snapshot", "Los materiales de instantánea contradicen el diff_local del intento")
            require(commits == (data["commit_base"], data["commit_candidato"]), "diff_local no coincide con los materiales")
        return commits

    def review(self):
        state = "ilegible"
        try:
            record = self.result
            require(isinstance(record, dict), "Resultado inválido")
            state = record.get("estado")
            version = record.get("version_registro", 1)
            require(state in REPORT_STATES, "El registro no contiene un informe finalizado")
            require(type(version) is int and version in (1, 2), "Versión de registro desconocida")
            if state != "informe_disponible":
                require("respuesta" in record and record["respuesta"] is None,
                        "El resultado de un intento incompleto debe incluir respuesta nula")
                require("revisor" in record and (record["revisor"] is None or isinstance(record["revisor"], dict)),
                        "Campo revisor ausente o inválido en el resultado del intento")
                message = "El registro no contiene un informe finalizado"
                detail = record.get("detalle")
                return Review(state, message, artifacts=self.artifacts,
                              incomplete_detail=detail if isinstance(detail, str) and detail else message)
            reviewer = record.get("revisor")
            require(isinstance(reviewer, dict) and reviewer.get("estado") == "finalizada"
                    and type(reviewer.get("codigo_salida")) is int and reviewer["codigo_salida"] == 0
                    and not reviewer.get("error_registro"), "Fallo técnico del revisor")
            origin = reviewer.get("procedencia")
            synthetic = origin == "fixture_sintetico"
            require(type(reviewer.get("invocaciones")) is int and reviewer["invocaciones"] == (0 if synthetic else 1),
                    "Presupuesto de invocaciones incoherente")
            if not synthetic:
                reservation = parse_json(self.read("reserva.json", 4096))
                require(isinstance(reservation, dict) and type(reservation.get("max_invocaciones")) is int
                        and reservation["max_invocaciones"] == 1, "Reserva de invocación inválida")
            materials = self.materials
            response = review_diff.validate_response(
                self.read("revisor/respuesta_original.json", review_diff.MAX_RESPONSE), materials)
            require(json.dumps(record.get("respuesta"), sort_keys=True) == json.dumps(response, sort_keys=True),
                    "Respuesta archivada inconsistente")
            return Review(state, materials=materials, findings=response["hallazgos"],
                          provenance=origin if origin in ("fixture_sintetico", "doble_local") else None,
                          artifacts=self.artifacts)
        except (OSError, ValueError, RecursionError) as error:
            return Review(state if isinstance(state, str) else "ilegible", str(error), artifacts=self.artifacts)


def read_review(directory):
    """Leer el contrato compartido por los informes reales y los fixtures del evaluador."""
    return ReviewArchive(directory).review()


class LocalGit:
    def __init__(self, repo):
        self.repo = repo
        self.environment = review_diff.local_git_inspection_environment()
        self.calls = 0

    def query(self, *args, input_bytes=None):
        self.calls += 1
        return review_diff.git(self.repo, self.environment, *args, input_bytes=input_bytes)

    def available_commits(self, commits):
        if not commits:
            return set()
        commits = sorted(commits)
        raw = self.query("cat-file", "--batch-check=%(objecttype)",
                         input_bytes=("\n".join(commits) + "\n").encode("ascii"))
        return {oid for oid, kind in zip(commits, raw.splitlines(), strict=True) if kind == b"commit"}

    def tree(self, commit, paths):
        raw = self.query("ls-tree", "--full-tree", "-z", commit, "--",
                         *(":(literal)" + path for path in sorted(paths)))
        entries = {}
        for item in raw.split(b"\0")[:-1]:
            header, path = item.split(b"\t", 1)
            mode, kind, oid = header.split()
            entries[path.decode("utf-8", "surrogateescape")] = (mode, kind, oid.decode("ascii"))
        return entries

    def tree_changes(self, old, new, *options, paths=()):
        return self.query("diff-tree", "-r", "--raw", "--no-abbrev", "--no-commit-id", "-z",
                          "--no-relative", "--no-ext-diff", "--no-textconv", *options, old, new, "--",
                          *(":(literal)" + path for path in sorted(paths)))

    def edited_renames(self, old, new, paths):
        raw = self.tree_changes(old, new, "--find-renames=50%", f"-l{RENAME_LIMIT}", paths=paths)
        fields = iter(raw.split(b"\0")[:-1])
        result = {}
        for header, path in zip(fields, fields):
            if header.split()[-1].startswith(b"R"):
                destination = next(fields)
                result[path.decode("utf-8", "surrogateescape")] = destination.decode("utf-8", "surrogateescape")
        return result

    def renames(self, old, new, selected_old, selected_new):
        raw = self.tree_changes(old, new, "--no-renames")
        fields = iter(raw.split(b"\0")[:-1])
        deleted, added = defaultdict(list), defaultdict(list)
        for header, path in zip(fields, fields, strict=True):
            old_mode, new_mode, old_blob, new_blob, status = header.removeprefix(b":").split()
            name = path.decode("utf-8", "surrogateescape")
            if status == b"D" and old_mode in MODES:
                deleted[old_blob].append(name)
            elif status == b"A" and new_mode in MODES:
                added[new_blob].append(name)
        links = {paths[0]: (added[blob][0], "renombre_git_blob_identico")
                 for blob, paths in deleted.items() if len(paths) == len(added.get(blob, ())) == 1}
        remaining_old = {path for paths in deleted.values() for path in paths} - links.keys()
        remaining_new = {path for paths in added.values() for path in paths} - {row[0] for row in links.values()}
        edited_paths = remaining_old | remaining_new
        if (not (remaining_old & selected_old and remaining_new & selected_new)
                or max(len(remaining_old), len(remaining_new)) > RENAME_LIMIT
                or sum(len(path.encode("utf-8", "surrogateescape")) for path in edited_paths) > 32768):
            return links
        for old_name, new_name in self.edited_renames(old, new, edited_paths).items():
            if old_name not in selected_old or new_name not in selected_new:
                continue
            other_destinations = remaining_new - {new_name}
            other_origins = remaining_old - {old_name}
            # Aislar una punta del renombre para que la asignación global de Git
            # no oculte una alternativa al retirar su pareja preferida.
            if other_destinations and self.edited_renames(old, new, {old_name} | other_destinations):
                continue
            if other_origins and self.edited_renames(old, new, {new_name} | other_origins):
                continue
            links[old_name] = new_name, "renombre_git_con_edicion_unico"
        return links


def checked_sources(tree, files, side):
    result = {}
    for path, file in files.items():
        source = file[side]
        if source is None:
            result[path] = path not in tree
            continue
        entry = tree.get(path)
        result[path] = entry is not None and entry[0] in MODES and entry[1:] == (b"blob", source["blob"])
    return result


def file_routes(older, later, git):
    """Mapear el alcance por lado. Las rutas sin pareja conservan su propio motivo."""
    old_scope, new_scope = {}, {}
    links = {}
    paths = older.files.keys() | later.files.keys()
    trees = {}

    def tree(commit):
        if commit not in trees:
            trees[commit] = git.tree(commit, paths)
        return trees[commit]

    cross = [(old, later.commits[side]) for side, old in older.commits.items()
             if side in later.commits and old != later.commits[side]]
    try:
        available = git.available_commits({oid for endpoints in cross for oid in endpoints})
    except (OSError, ValueError, subprocess.SubprocessError):
        available = set()
    for side, old_commit in older.commits.items():
        new_commit = later.commits.get(side)
        old_paths = {path for path, file in older.files.items() if file[side] is not None}
        new_paths = {path for path, file in later.files.items() if new_commit and file[side] is not None}
        old_scope.update({(side, path): "archivo_fuera_de_alcance" for path in sorted(old_paths)})
        if new_commit is None:
            old_scope.update({(side, path): "lado_fuera_de_alcance" for path in sorted(old_paths)})
            continue
        new_scope.update({(side, path): "archivo_fuera_de_alcance" for path in sorted(new_paths)})
        renamed = {}
        if old_commit != new_commit:
            try:
                require({old_commit, new_commit} <= available, "Faltan commits de la comparación")
                old_tree, new_tree = tree(old_commit), tree(new_commit)
                old_valid = checked_sources(old_tree, older.files, side)
                new_valid = checked_sources(new_tree, later.files, side)
            except (OSError, ValueError, subprocess.SubprocessError):
                old_scope.update({(side, path): "git_no_disponible" for path in sorted(old_paths)})
                new_scope.update({(side, path): "git_no_disponible" for path in sorted(new_paths)})
                continue
            missing_old = old_paths - new_tree.keys()
            missing_new = new_paths - old_tree.keys()
            if missing_old and missing_new:
                try:
                    renamed = git.renames(old_commit, new_commit, missing_old, missing_new)
                except (OSError, ValueError, subprocess.SubprocessError):
                    old_scope.update({(side, path): "renombre_no_verificable" for path in sorted(missing_old)})
                    new_scope.update({(side, path): "renombre_no_verificable" for path in sorted(missing_new)})
            for scope, missing, names in ((old_scope, missing_old, renamed),
                                          (new_scope, missing_new, {row[0] for row in renamed.values()})):
                for path in sorted(missing.difference(names)):
                    if scope[side, path] == "archivo_fuera_de_alcance":
                        scope[side, path] = "ruta_ausente_en_el_otro_commit"
        else:
            old_valid = dict.fromkeys(old_paths, True)
            new_valid = dict.fromkeys(new_paths, True)

        for path in sorted(old_paths):
            new_path, reason = renamed.get(path, (path, "misma_ruta"))
            if path in new_paths:
                new_path, reason = path, "misma_ruta"
            if not old_valid[path]:
                old_scope[side, path] = "material_no_coincide_con_git"
                continue
            if new_path not in new_paths:
                continue
            if not new_valid[new_path] or (old_commit == new_commit and
                    older.files[path][side]["blob"] != later.files[new_path][side]["blob"]):
                old_scope[side, path] = new_scope[side, new_path] = "material_no_coincide_con_git"
                continue
            links[side, path] = new_path, reason
            old_scope[side, path] = new_scope[side, new_path] = "en_alcance"
        for path in sorted(new_paths):
            if not new_valid[path]:
                new_scope[side, path] = "material_no_coincide_con_git"
    for side in later.commits.keys() - older.commits.keys():
        for path, file in sorted(later.files.items()):
            if file[side] is not None:
                new_scope[side, path] = "lado_fuera_de_alcance"
    return links, old_scope, new_scope


class SourceIndex:
    def __init__(self, source, block_paths):
        self.blob = source["blob"]
        self.text = source["texto"]
        self.lines = review_diff.source_lines(self.text)
        self.windows = {}
        self.contexts = {}
        self.shapes = {}
        self.block_paths = block_paths

    @cached_property
    def counts(self):
        return Counter(self.lines)

    @cached_property
    def syntax(self):
        try:
            return ast.parse(self.text)
        except (SyntaxError, ValueError, RecursionError):
            return None

    def occurrences(self, window):
        width = len(window)
        if width not in self.windows:
            self.windows[width] = Counter(tuple(self.lines[start:start+width])
                                          for start in range(len(self.lines) - width + 1))
        return self.windows[width][window]

    def context(self, line):
        key = ("python", line)
        if key not in self.contexts:
            try:
                self.contexts[key] = python_context(self.syntax, line)
            except RecursionError:
                self.contexts[key] = None
        return self.contexts[key]

    @cached_property
    def line_offsets(self):
        return [0, *(match.end() for match in re.finditer("\n", self.text))]

    def braced_context(self, index, evidence):
        key = ("braces", index)
        if key not in self.contexts:
            start = self.line_offsets[index]
            self.contexts[key] = braced_line(self.text, start, start + len(self.lines[index]), self.block_paths)
        regions, initial = self.contexts[key]
        if regions is None:
            return None
        starts = [match.start() for match in re.finditer(r"(?=" + re.escape(evidence) + ")", self.lines[index])]
        contexts = []
        for start, end, context in regions:
            position = bisect_left(starts, end)
            if not position or starts[position - 1] + len(evidence) <= start:
                continue
            if context == UNKNOWN_BLOCK:
                return None
            if not contexts or context != contexts[-1]:
                contexts.append(context)
        if contexts:
            return tuple(contexts)
        return (initial,) if not regions and initial != UNKNOWN_BLOCK else None

    @cached_property
    def python_multiline_string(self):
        return PYTHON_MULTILINE_STRING.search(self.text) is not None

    @cached_property
    def python_shapes(self):
        return python_line_shapes(self.text) or {}

    def shape(self, index, *, python):
        key = python, index
        if key not in self.shapes:
            line = self.lines[index]
            if not python:
                shape = line_shape(line)
            else:
                # Una línea simple evita tokenizar el archivo completo. Las cadenas
                # multilínea y los fragmentos abiertos necesitan su contexto.
                local = None if self.python_multiline_string else python_line_shapes(line.lstrip(" \t\f"))
                shape = self.python_shapes.get(index + 1) if local is None else local.get(1)
            self.shapes[key] = shape
        return self.shapes[key]


def braced_block_id(block_paths, parent, guard):
    # Un else que conserva ese prefijo carece de un if corroborado.
    if parent == UNKNOWN_BLOCK or guard[:1] == ("else",):
        return UNKNOWN_BLOCK
    return block_paths.setdefault((parent, guard), len(block_paths) + 1)


def braced_line(text, start, end, block_paths):
    """Localizar el contexto de los tokens de código de la línea citada."""
    blocks, tokens = [(0, (), 0, None)], []
    regions = []
    initial = None
    previous_block = ()
    parentheses = 0
    header_start = 0
    for token in BRACED_TOKEN.finditer(text):
        if token.start() >= end:
            break
        context, _, depth, _ = blocks[-1]
        on_line = token.end() > start
        if on_line and initial is None:
            initial = context
        if token.group("comment"):
            continue
        value = token.group()
        position = len(tokens)
        tokens.append(value)
        if value == "{":
            # La rama else depende también de la condición del bloque previo.
            guard = tuple(tokens[header_start:position])
            if guard[:1] == ("else",) and previous_block[:1] == ("if",):
                guard = previous_block + guard
            block = braced_block_id(block_paths, context, guard)
            # Un bloque dentro de una expresión parentizada forma parte de
            # la cabecera externa, por ejemplo una lambda usada en un if.
            resume = (header_start, previous_block) if parentheses > depth else None
            blocks.append((block, guard, parentheses, resume))
            header_start = position + 1
            previous_block = ()
        elif value == "}":
            if len(blocks) == 1:
                return None, None
            _, previous_block, _, resume = blocks.pop()
            if resume is None:
                header_start = position + 1
            else:
                header_start, previous_block = resume
        elif value == ";" and parentheses == depth:
            header_start = position + 1
            previous_block = ()
        else:
            if on_line:
                if value == "else" and position == header_start:
                    associated_if = previous_block if previous_block[:1] == ("if",) else ()
                    context = braced_block_id(block_paths, context, associated_if + ("else",))
                regions.append((token.start() - start, token.end() - start, context))
            parentheses += (value == "(") - (value == ")")
    return regions, blocks[-1][0] if initial is None else initial


def context_marker(node, field):
    kind = type(node).__name__
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        if field == "cabecera":
            return kind, node.name, field, ast.dump(node.args)
        return kind, node.name, field
    if isinstance(node, ast.ClassDef):
        bases = tuple(ast.dump(base) for base in node.bases) if field == "cabecera" else ()
        return kind, node.name, field, bases
    if isinstance(node, (ast.If, ast.While)):
        return kind, ast.dump(node.test), field
    if isinstance(node, (ast.For, ast.AsyncFor)):
        return kind, ast.dump(node.target), ast.dump(node.iter), field
    if isinstance(node, (ast.With, ast.AsyncWith)):
        return kind, tuple(ast.dump(item) for item in node.items), field
    if isinstance(node, (ast.Try, ast.TryStar)):
        return kind, field
    if isinstance(node, ast.ExceptHandler):
        return kind, ast.dump(node.type) if node.type is not None else "", field
    if isinstance(node, ast.Match):
        return kind, ast.dump(node.subject), field
    if isinstance(node, ast.match_case):
        return kind, ast.dump(node.pattern), ast.dump(node.guard) if node.guard is not None else ""
    return None


def python_context(tree, line):
    """Localizar el contexto léxico y las ramas que contienen la línea citada."""
    def covers(child):
        if isinstance(child, ast.match_case):
            return child.pattern.lineno <= line <= child.body[-1].end_lineno
        return isinstance(child, (ast.stmt, ast.ExceptHandler)) and child.lineno <= line <= child.end_lineno

    location = []
    node = tree
    while True:
        children = [(field, child) for field, values in ast.iter_fields(node) if isinstance(values, list)
                    for child in values if covers(child)]
        if not children:
            marker = context_marker(node, "cabecera")
            return tuple(location if marker is None else [*location, marker])
        field, child = children[0]
        marker = context_marker(node, field)
        if marker is not None:
            location.append(marker)
        node = child


def literal_context(old, new, old_index, new_index, *, python):
    old_lines, new_lines = old.lines, new.lines
    line = old_lines[old_index]
    unique = old.counts[line] == new.counts[line] == 1
    for radius in (1, 2, 3):
        if min(old_index, new_index, len(old_lines) - old_index - 1, len(new_lines) - new_index - 1) < radius:
            break
        window = tuple(old_lines[old_index-radius:old_index+radius+1])
        if tuple(new_lines[new_index-radius:new_index+radius+1]) != window:
            break
        if old.occurrences(window) == new.occurrences(window) == 1:
            return "linea_literal_con_contexto_unico"
    if unique and min(len(old_lines), len(new_lines)) == 1:
        return "linea_literal_unica_en_archivo_de_una_linea"
    if unique and python:
        for direction in (-1, 1):
            for step in (1, 2, 3):
                left, right = old_index + direction * step, new_index + direction * step
                if not (0 <= left < len(old_lines) and 0 <= right < len(new_lines)):
                    break
                neighbor = old_lines[left]
                if neighbor != new_lines[right]:
                    break
                if any(char.isalnum() for char in neighbor):
                    return "linea_literal_unica_con_linea_vecina"
    return None


def line_evidence(old, new, left, right, *, python):
    """Exigir línea literal, contexto inequívoco y rama léxica compatible."""
    old_index, new_index = left["linea"] - 1, right["linea"] - 1
    if old.lines[old_index] != new.lines[new_index]:
        return None, None
    if old.blob == new.blob:
        return ("blob_identico_misma_linea" if old_index == new_index else None), None
    reason = literal_context(old, new, old_index, new_index, python=python)
    if not reason:
        return None, None
    if python:
        if old.syntax is None and new.syntax is None:
            return (None if reason == "linea_literal_unica_con_linea_vecina" else reason), None
        if old.syntax is None or new.syntax is None:
            return None, None
        before, after = old.context(old_index + 1), new.context(new_index + 1)
        if before is None or before != after:
            return None, None
    else:
        before = old.braced_context(old_index, left["evidencia"])
        after = new.braced_context(new_index, right["evidencia"])
        if before is None or after is None:
            return None, "contexto_de_bloque_no_confirmado"
        if before != after:
            return None, "contexto_de_bloque_distinto"
    return reason, None


def anchored_replacements(old, new):
    """Ubicaciones posibles dentro de una sustitución acotada, nunca parejas."""
    opcodes = SequenceMatcher(None, old.lines, new.lines).get_opcodes()
    replacements = set()
    for index, (tag, start, end, new_start, new_end) in enumerate(opcodes):
        if tag != "replace" or end - start != new_end - new_start:
            continue
        # Limitar las anclas al tramo igual contiguo a la sustitución.
        begin = max(opcodes[index - 1][1], start - 3) if index and opcodes[index - 1][0] == "equal" else start
        following = index + 1 < len(opcodes) and opcodes[index + 1][0] == "equal"
        finish = min(opcodes[index + 1][2], end + 3) if following else end
        anchors = old.lines[begin:start] + old.lines[end:finish]
        if any(old.counts[line] == new.counts[line] == 1 and any(char.isalnum() for char in line) for line in anchors):
            replacements.update(zip(range(start, end), range(new_start, new_end), strict=True))
    return replacements


def line_shape(line):
    """Conservar operadores y literales aunque cambien los identificadores."""
    tokens = (token.group() for token in BRACED_TOKEN.finditer(line) if not token.group("comment"))
    return tuple(None if token.isidentifier() and not iskeyword(token) else token for token in tokens)


def python_line_shapes(text):
    """Conservar la forma por línea, incluidos los fragmentos de literales."""
    shapes = defaultdict(list)
    ignored = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT,
               tokenize.DEDENT, tokenize.ENDMARKER}
    try:
        for token in tokenize.generate_tokens(StringIO(text).readline):
            if token.type in ignored:
                continue
            if token.type == tokenize.ERRORTOKEN:
                return None
            line = token.start[0]
            if token.type == tokenize.NAME and not iskeyword(token.string):
                shapes[line].append(None)
            else:
                for index, part in enumerate(token.string.split("\n"), line):
                    shapes[index].append(part)
    except (tokenize.TokenError, IndentationError):
        return None
    return {line: tuple(shape) for line, shape in shapes.items()}


def normalize_message(message):
    parts = []
    stop = 0
    for literal in QUOTED_MESSAGE.finditer(message):
        parts.append(re.sub(r"\s+", " ", unicodedata.normalize("NFC", message[stop:literal.start()])))
        parts.append(literal.group())
        stop = literal.end()
    parts.append(re.sub(r"\s+", " ", unicodedata.normalize("NFC", message[stop:])))
    return "".join(parts).strip()


def claim(finding):
    return tuple(normalize_message(finding[field]) for field in ("impacto", "comprobacion"))


def findings_graph(older, later, links):
    matches, doubts = {}, {}
    sources = {}
    block_paths = {}
    later_claims = [claim(finding) for finding in later.findings]
    replacements = cache(anchored_replacements)

    def index_source(source):
        if source["blob"] not in sources:
            sources[source["blob"]] = SourceIndex(source, block_paths)
        return sources[source["blob"]]

    transferable = {}
    for side in older.commits.keys() & later.commits.keys():
        old_paths = {path for path, file in older.files.items() if file[side] is not None}
        new_paths = {path for path, file in later.files.items() if file[side] is not None}
        if old_paths == new_paths and all(links.get((side, path)) == (path, "misma_ruta") for path in old_paths):
            transferable[side] = sorted(old_paths)

    def unique_in_review(review, role, paths, line):
        return sum(index_source(review.files[path][role]).counts[line] for path in paths) == 1

    for old_index, left in enumerate(older.findings, 1):
        side, path = left["lado"], left["archivo"]
        route_path, route_reason = links.get((side, path), (None, None))
        old_source = index_source(older.files[path][side])
        left_line = left["linea"] - 1
        literal = old_source.lines[left_line]
        old_claim = claim(left)
        for new_index, right in enumerate(later.findings, 1):
            pair = old_index, new_index
            new_side, new_path = right["lado"], right["archivo"]
            new_source = index_source(later.files[new_path][new_side])
            right_line = right["linea"] - 1
            same_claim = old_claim == later_claims[new_index - 1]
            old_python, new_python = path.endswith(".py"), new_path.endswith(".py")
            python = old_python and new_python
            if (new_side, new_path) == (side, route_path):
                location, conflict = line_evidence(old_source, new_source, left, right, python=python)
                if same_claim and location:
                    matches[pair] = [route_reason, location, "mismo_impacto_y_comprobacion"]
                elif location:
                    doubts[pair] = "mensaje_distinto_en_misma_linea"
                elif conflict:
                    doubts[pair] = conflict
                elif same_claim:
                    doubts[pair] = "ubicacion_no_confirmada"
                elif (literal != new_source.lines[right_line]
                      and (left_line, right_line) in replacements(old_source, new_source)
                      and (shape := old_source.shape(left_line, python=old_python)) is not None
                      and shape == new_source.shape(right_line, python=new_python)):
                    doubts[pair] = "linea_y_mensaje_reescritos_en_mismo_tramo"
            elif same_claim and literal == new_source.lines[right_line]:
                if side != new_side:
                    doubts[pair] = "lado_del_hallazgo_distinto"
                    continue
                paths = transferable.get(side, ())
                location, conflict = line_evidence(old_source, new_source, left, right, python=python)
                if (path != new_path and location in ("linea_literal_con_contexto_unico", "blob_identico_misma_linea")
                        and path in paths and new_path in paths
                        and unique_in_review(older, side, paths, literal)
                        and unique_in_review(later, side, paths, literal)):
                    matches[pair] = ["traslado_entre_archivos_en_alcance", location, "mismo_impacto_y_comprobacion"]
                else:
                    doubts[pair] = conflict or "identidad_de_ruta_no_confirmada"
    return matches, doubts


def finding(review, index):
    return {"indice": index, **review.findings[index - 1]}


def classify_unpaired(result, reviews, scopes, doubts):
    """Clasificar con las alternativas que siguen abiertas y el alcance original."""
    for bucket in BUCKETS[1:]:
        result[bucket] = []
    scope_summary = result["alcance"]
    changed_criteria = scope_summary is not None and (
        scope_summary["criterios_retirados"] or scope_summary["criterios_añadidos"])
    for axis, (name, review, scope, bucket) in enumerate(zip(
            REVISIONS, reviews, scopes, ("no_observados_en_posterior", "solo_posterior"))):
        matched = {row[name]["indice"] for row in result["en_ambas"]}
        for index, item in enumerate(review.findings or [], 1):
            if index in matched:
                continue
            reasons = set()
            if scope is None:
                reasons.add("falta_informe_completo")
            elif (why := scope[item["lado"], item["archivo"]]) != "en_alcance":
                reasons.add(why)
            if changed_criteria:
                reasons.add("criterios_distintos")
            alternatives = []
            for pair, reason in doubts.items():
                if pair[axis] == index:
                    alternatives.append(pair[1 - axis])
                    reasons.add(reason)
            hit = finding(review, index)
            if reasons:
                result["indeterminados"].append({"revision": name, "hallazgo": hit,
                                                 "motivos": sorted(reasons), "alternativas": sorted(alternatives)})
            else:
                result[bucket].append(hit)
    result["recuentos"] = {name: len(result[name]) for name in BUCKETS}


def automatic_comparison(older, later, git):
    result = {"version": 1, "estado": "completa", "anterior": older.summary(), "posterior": later.summary(),
              "alcance": None, "en_ambas": []}
    old_scope, new_scope = None, None
    doubts = {}
    if older.findings is None or later.findings is None:
        result["estado"] = "incompleta"
    else:
        links, old_scope, new_scope = file_routes(older, later, git)
        old_criteria = older.materials["criterios"]
        new_criteria = later.materials["criterios"]
        removed = list(dict.fromkeys(value for value in old_criteria if value not in new_criteria))
        added = list(dict.fromkeys(value for value in new_criteria if value not in old_criteria))
        result["alcance"] = {
            "criterios_retirados": removed, "criterios_añadidos": added,
            "archivos_enlace": [{"lado": side, "anterior": path, "posterior": new_path, "motivo": reason}
                                for (side, path), (new_path, reason) in sorted(links.items())],
            **{name: [{"lado": side, "archivo": path, "motivo": reason}
                      for (side, path), reason in sorted(scope.items()) if reason != "en_alcance"]
               for name, scope in (("sin_equivalente_posterior", old_scope), ("sin_equivalente_anterior", new_scope))},
        }
        edges, doubts = findings_graph(older, later, links)
        old_degree = Counter(left for left, _ in edges)
        new_degree = Counter(right for _, right in edges)
        paired = set()
        for (left, right), reasons in edges.items():
            if old_degree[left] == new_degree[right] == 1:
                result["en_ambas"].append({"anterior": finding(older, left), "posterior": finding(later, right),
                                           "motivos": reasons})
                paired.add((left, right))
            else:
                doubts[left, right] = "emparejamiento_no_univoco"
        resolved_old = {left for left, _ in paired}
        resolved_new = {right for _, right in paired}
        doubts = {pair: reason for pair, reason in doubts.items()
                  if pair[0] not in resolved_old and pair[1] not in resolved_new}
    scopes = old_scope, new_scope
    classify_unpaired(result, (older, later), scopes, doubts)
    return result, scopes, doubts


def compare(older, later, git):
    result, _, _ = automatic_comparison(older, later, git)
    return result


def finding_digest(hit):
    fields = {key: value for key, value in hit.items() if key != "indice"}
    return digest(json.dumps(fields, sort_keys=True).encode("ascii"))


def decision_template(automatic, reviews, doubts):
    observations = []
    identities = {}
    occurrences = Counter()
    for row in automatic["indeterminados"]:
        side, hit = row["revision"], row["hallazgo"]
        sha = finding_digest(hit)
        occurrences[side, sha] += 1
        reference = f"{sha}:{occurrences[side, sha]}"
        identities[side, hit["indice"]] = reference
        observations.append({"id": reference, **row})
    return {
        "version": DECISIONS_VERSION,
        "revisiones": {side: review.fingerprint for side, review in zip(REVISIONS, reviews)},
        "hallazgos_indeterminados": observations,
        "decisiones": [
            {"anterior": identities["anterior", left], "posterior": identities["posterior", right],
             "motivo_automatico": reason, "decision": None, "justificacion": ""}
            for (left, right), reason in sorted(doubts.items())
        ],
    }


def read_decisions(path, template):
    document = parse_json(regular_bytes(path, MAX_DECISIONS_FILE))
    require(isinstance(document, dict) and set(document) == set(template),
            "Campos del archivo inválidos. Usa una plantilla de --generar-decisiones.")
    require(type(document["version"]) is int and document["version"] == DECISIONS_VERSION,
            f"Versión de decisiones inválida. Se requiere la versión {DECISIONS_VERSION}.")
    require(document["revisiones"] == template["revisiones"],
            "Las huellas no corresponden al par ordenado. Comprueba --anterior y --posterior "
            "o genera una plantilla para los informes actuales.")
    require(document["hallazgos_indeterminados"] == template["hallazgos_indeterminados"],
            "El catálogo de hallazgos indeterminados cambió. Comprueba los objetos Git y la plantilla original.")
    rows = document["decisiones"]
    require(isinstance(rows, list), "decisiones debe ser una lista.")
    candidates = {(row["anterior"], row["posterior"]): row["motivo_automatico"] for row in template["decisiones"]}
    observations = {(row["revision"], row["id"]): row["hallazgo"] for row in template["hallazgos_indeterminados"]}
    seen = {}
    claimed = {}
    valid = {}
    for index, row in enumerate(rows):
        label = f"decisiones[{index}]"
        require(isinstance(row, dict) and set(row) ==
                {"anterior", "posterior", "motivo_automatico", "decision", "justificacion"},
                f"{label}: conserva los campos de la pareja generada.")
        references = tuple(row[side] for side in REVISIONS)
        for side, reference in zip(REVISIONS, references):
            require(isinstance(reference, str) and (side, reference) in observations,
                    f"{label}: referencia {side} inexistente. Usa el id de la plantilla.")
        require(references in candidates and row["motivo_automatico"] == candidates[references],
                f"{label}: la pareja y su motivo deben coincidir con una alternativa automática.")
        require(references not in seen,
                f"{label}: hay decisiones duplicadas o contradictorias para la misma pareja "
                f"(primera entrada: {seen.get(references)}). Deja una sola fila.")
        seen[references] = label
        verdict, reason = row["decision"], row["justificacion"]
        if verdict is None:
            require(reason == "", f"{label}: deja la justificación vacía si la decisión sigue pendiente.")
            continue
        require(verdict in ("misma", "distintas"), f"{label}: decide con misma, distintas o null.")
        utf8(reason, 2000, f"{label}.justificacion", nonblank=True)
        endpoints = tuple(zip(REVISIONS, references))
        if verdict == "misma":
            for side, reference in endpoints:
                require((side, reference) not in claimed,
                        f"{label}: el hallazgo {side} ya está emparejado en {claimed.get((side, reference))}. "
                        "Confirma una sola pareja por hallazgo.")
                claimed[side, reference] = label
        left, right = (observations[endpoint] for endpoint in endpoints)
        valid[left["indice"], right["indice"]] = {
            **row, "procedencia": "humana", "hallazgos": {"anterior": left, "posterior": right},
        }
    return valid


def apply_decisions(automatic, reviews, scopes, doubts, decisions):
    effective = {**automatic, "en_ambas": list(automatic["en_ambas"]),
                 "automatico": automatic, "decisiones_manuales": []}
    matched_left, matched_right = set(), set()
    for (left, right), decision in sorted(decisions.items()):
        effective["decisiones_manuales"].append(decision)
        if decision["decision"] == "misma":
            effective["en_ambas"].append({**decision["hallazgos"], "motivos": ["confirmacion_humana"],
                                           "procedencia": "humana", "justificacion": decision["justificacion"]})
            matched_left.add(left)
            matched_right.add(right)
    remaining = {(left, right): reason for (left, right), reason in doubts.items()
                 if (left, right) not in decisions and left not in matched_left and right not in matched_right}
    classify_unpaired(effective, reviews, scopes, remaining)
    return effective


def decisions_for_pair(automatic, reviews, doubts, path):
    return read_decisions(path, decision_template(automatic, reviews, doubts))


def terminal_text(result):
    def location(item):
        return f'#{item["indice"]} {item["archivo"]!r}:{item["linea"]} ({item["lado"]})'

    if "automatico" in result:
        lines = ["Resultado automático", terminal_text(result["automatico"]), "",
                 f'Decisiones humanas: {len(result["decisiones_manuales"])}']
        for row in result["decisiones_manuales"]:
            hits = row["hallazgos"]
            lines.append(f'  {location(hits["anterior"])} → {location(hits["posterior"])}'
                         f' · {row["decision"]} · {row["justificacion"]!r}'
                         f' · duda automática: {row["motivo_automatico"]}')
        lines.extend(("", "Resultado efectivo"))
    else:
        lines = []
    lines.append(f'Comparación {result["estado"]}')
    for side in ("anterior", "posterior"):
        review = result[side]
        count = "desconocido" if review["hallazgos"] is None else review["hallazgos"]
        state = review["estado"]
        lines.append(f'{side}: {state if state.isidentifier() else repr(state)} · hallazgos: {count}')
        if review["detalle"]:
            lines.append(f'  Detalle: {review["detalle"]!r}')
    for name in BUCKETS:
        lines.append(f'{name}: {result["recuentos"][name]}')
        for item in result[name]:
            if name == "en_ambas":
                lines.append(f'  {location(item["anterior"])} → {location(item["posterior"])}'
                             + f' · {item["posterior"]["impacto"]!r} · {", ".join(item["motivos"])}')
            elif name == "indeterminados":
                lines.append(f'  {item["revision"]}: {location(item["hallazgo"])}'
                             + f' · {item["hallazgo"]["impacto"]!r} · {", ".join(item["motivos"])}'
                             + f' · alternativas: {item["alternativas"]}')
            else:
                lines.append(f'  {location(item)} · {item["impacto"]!r}')
    if result["alcance"] is not None:
        for field in ("criterios_retirados", "criterios_añadidos"):
            for criterion in result["alcance"][field]:
                lines.append(f'{field}: {criterion!r}')
        for field in ("sin_equivalente_posterior", "sin_equivalente_anterior"):
            for item in result["alcance"][field]:
                lines.append(f'{field}: {item["archivo"]!r} ({item["lado"]}) · {item["motivo"]}')
    lines.append("Una omisión del informe posterior por sí sola no acredita una corrección.")
    return "\n".join(lines)


def markdown_literal(value):
    """Delimitar rutas y texto del informe como código en línea de CommonMark."""
    value = " ".join(value.splitlines())
    value = "".join(
        ascii(char)[1:-1] if unicodedata.category(char) in ("Cc", "Cf", "Cs") else char
        for char in value
    )
    delimiter = "`" * (1 + max(map(len, re.findall(r"`+", value)), default=0))
    if value.startswith((" ", "`")) or value.endswith((" ", "`")):
        value = f" {value} "
    return f"{delimiter}{value}{delimiter}"


def markdown_path(path):
    # Son los dos separadores de splitlines() admitidos por valid_path().
    # Una barra inversa distingue la marca literal porque no se admite en rutas.
    for separator, marker in (("\u2028", "<U+2028>"), ("\u2029", "<U+2029>")):
        path = path.replace(marker, "\\" + marker).replace(separator, marker)
    return markdown_literal(path)


MARKDOWN_SIDES = {"base": "base", "candidato": "candidato", "snapshot": "instantánea"}
MARKDOWN_REASONS = {
    "criterios_distintos": "se usaron criterios distintos",
    "git_no_disponible": "no se pudieron consultar los objetos Git necesarios",
    "renombre_no_verificable": "no se pudo verificar un posible renombre",
    "material_no_coincide_con_git": "los materiales discrepan de los objetos Git",
    "contexto_de_bloque_no_confirmado": "no se pudo confirmar el contexto del bloque",
    "contexto_de_bloque_distinto": "cambió el contexto del bloque",
    "mensaje_distinto_en_misma_linea": "los mensajes difieren en la misma línea",
    "ubicacion_no_confirmada": "no se pudo confirmar la ubicación equivalente",
    "linea_y_mensaje_reescritos_en_mismo_tramo": "se reescribieron la línea y el mensaje en el mismo tramo",
    "lado_del_hallazgo_distinto": "los hallazgos corresponden a lados distintos",
    "identidad_de_ruta_no_confirmada": "no se pudo confirmar la correspondencia entre rutas",
    "emparejamiento_no_univoco": "hay más de una correspondencia posible",
}


def markdown_reason(reason, other, side):
    if reason == "archivo_fuera_de_alcance":
        scope_side = "instantánea" if side == "snapshot" else f"lado {MARKDOWN_SIDES[side]}"
        return f"fuera del alcance de la revisión {other} ({scope_side})"
    if reason == "lado_fuera_de_alcance":
        return f"la revisión {other} no cubre ese lado"
    if reason == "ruta_ausente_en_el_otro_commit":
        return f"la ruta no figura en el commit correspondiente de la revisión {other}"
    if reason == "falta_informe_completo":
        return f"falta el informe completo de la revisión {other}"
    return MARKDOWN_REASONS[reason]


def markdown_text(result):
    def location(hit):
        return f'{markdown_path(hit["archivo"])}:{hit["linea"]} ({MARKDOWN_SIDES[hit["lado"]]})'

    lines = []
    for revision in REVISIONS:
        review = result[revision]
        commits = review.get("commits", {})
        if review["hallazgos"] is None:
            description = "Informe incompleto. Se desconoce el número de hallazgos."
        else:
            description = " → ".join(f"`{commit[:12]}`" for commit in commits.values())
        lines.append(f"- **Revisión {revision}** · {description}")

    lines.extend(("", "## Hallazgos nuevos", ""))
    for hit in result["solo_posterior"]:
        lines.append(f'- {location(hit)} · {markdown_literal(hit["impacto"])}')
    if not result["solo_posterior"]:
        lines.append("La comparación no confirma hallazgos nuevos.")

    scope = result["alcance"]
    lines.extend(("", "## Dudas pendientes", ""))
    for row in result["indeterminados"]:
        revision = row["revision"]
        other = "posterior" if revision == "anterior" else "anterior"
        hit = row["hallazgo"]
        reasons = ", ".join(markdown_reason(reason, other, hit["lado"]) for reason in row["motivos"])
        lines.append(f'- {location(hit)} · Revisión {revision} · {markdown_literal(hit["impacto"])} · {reasons}.')
    if not result["indeterminados"]:
        if scope is None:
            lines.append("Falta al menos un informe completo para determinar si hay dudas pendientes.")
        elif scope["criterios_retirados"] or scope["criterios_añadidos"]:
            lines.append("Las revisiones aplicaron criterios distintos.")
        else:
            lines.append("La comparación no identifica hallazgos pendientes de clasificar.")

    lines.extend(("", "## Archivos sin cobertura equivalente", ""))
    if scope is None:
        lines.append("La cobertura queda sin determinar porque falta al menos un informe completo.")
    else:
        for revision, other in (REVISIONS, REVISIONS[::-1]):
            for entry in scope[f"sin_equivalente_{other}"]:
                path = markdown_path(entry["archivo"])
                side = MARKDOWN_SIDES[entry["lado"]]
                reason = markdown_reason(entry["motivo"], other, entry["lado"])
                lines.append(f"- {path} ({side}) · Registrado en la revisión {revision} · {reason}.")
        if not (scope["sin_equivalente_posterior"] or scope["sin_equivalente_anterior"]):
            lines.append("La comparación no identifica rutas sin cobertura equivalente.")
    lines.extend(("", "La ausencia de un hallazgo en la revisión posterior no acredita su corrección."))
    return "\n".join(lines)


def exit_code(result, ci):
    if result["estado"] == "incompleta":
        return 2
    if not ci:
        return 0
    scope = result["alcance"]
    if result["indeterminados"] or any(scope[name] for name in (
            "criterios_retirados", "criterios_añadidos", "sin_equivalente_posterior", "sin_equivalente_anterior")):
        return 2
    return int(bool(result["solo_posterior"]))


def selected_pair(locations):
    """Leer una vez los dos registros de diff y describir los mismos objetos que se compararán."""
    reviews, entries = [], {}
    for role in REVISIONS:
        location = locations[role]
        require(isinstance(location, str) and Path(location).is_absolute()
                and ".." not in Path(location).parts, f"{role}: se requiere el directorio absoluto guardado")
        directory = Path(location)
        archive = ReviewArchive(directory)
        review = archive.review()
        require(review.findings is not None, f"{role} {location!r}: {review.state} · {review.error}")
        require("candidato" in review.commits, f"{role} {location!r}: se requiere un informe de diff")
        try:
            archive.verified_local_commits(has_materials=True)
        except ValueError as error:
            raise ValueError(f"{role} {location!r}: {error}") from error
        entries[role] = {"directorio": location, "commit_base": review.commits["base"],
                         "commit_candidato": review.commits["candidato"], "estado": review.state,
                         "archivos": list(review.files), "hallazgos": len(review.findings), "huella": review.fingerprint}
        reviews.append(review)
    require(not Path(locations["anterior"]).samefile(locations["posterior"]),
            "Anterior y posterior deben ser dos ubicaciones distintas")
    return reviews, entries


def selection_digest(inventory_state, entries):
    # Una inversión completa de roles o un cambio de ruta entre copias también cambia esta huella.
    return digest(json.dumps([inventory_state, entries], sort_keys=True, ensure_ascii=True).encode("ascii"))


def read_selection(path):
    plan = parse_json(regular_bytes(path, 64 * 1024))
    require(isinstance(plan, dict) and set(plan) == {"version", "estado_inventario", "revisiones", "huella_seleccion"}
            and type(plan["version"]) is int and plan["version"] == 1
            and plan["estado_inventario"] in ("completa", "incompleta"), "Formato de selección no reconocido")
    entries = plan["revisiones"]
    require(isinstance(entries, dict) and set(entries) == set(REVISIONS)
            and all(isinstance(e, dict) and "directorio" in e for e in entries.values()),
            "La selección requiere las ubicaciones anterior y posterior")
    require(plan["huella_seleccion"] == selection_digest(plan["estado_inventario"], entries),
            "La selección guardada cambió. Vuelve a elegir las ubicaciones y los roles.")
    reviews, actual = selected_pair({role: entries[role]["directorio"] for role in REVISIONS})
    for role in REVISIONS:
        require(entries[role] == actual[role] and type(entries[role].get("hallazgos")) is int,
                f"{role} {actual[role]['directorio']!r}: el informe ya no coincide con la selección guardada")
    return reviews


def main(argv=None, *, prog=None):
    parser = argparse.ArgumentParser(prog=prog, description=__doc__, epilog=(
        "Elige --anterior y --posterior o reabre una pareja con --seleccion PLAN."))
    parser.add_argument("--repo", type=Path, default=Path("."),
                        help="Repositorio local con los commits (predeterminado: .)")
    parser.add_argument("--anterior", type=Path, help="Directorio del informe anterior")
    parser.add_argument("--posterior", type=Path, help="Directorio del informe posterior")
    parser.add_argument("--seleccion", type=Path, metavar="PLAN", help="Reabre en modo lectura una pareja guardada")
    parser.add_argument("--format", choices=("text", "json", "markdown"), default="text", help="Formato de salida")
    parser.add_argument("--ci", action="store_true",
                        help="Salida 1 si hay hallazgos solo posteriores y 2 ante incertidumbre o alcance distinto")
    manual = parser.add_mutually_exclusive_group()
    manual.add_argument("--generar-decisiones", type=Path, metavar="ARCHIVO",
                        help="Guarda las parejas indeterminadas en un JSON nuevo")
    manual.add_argument("--aplicar-decisiones", type=Path, metavar="ARCHIVO",
                        help="Aplica las decisiones del JSON al mismo par ordenado de informes")
    args = parser.parse_args(argv)
    if args.seleccion is None:
        if args.anterior is None or args.posterior is None:
            parser.error("Indica --anterior y --posterior, o bien --seleccion PLAN")
        reviews = read_review(args.anterior), read_review(args.posterior)
    else:
        if args.anterior or args.posterior or args.generar_decisiones:
            parser.error("--seleccion no se combina con --anterior, --posterior ni --generar-decisiones")
        try:
            reviews = read_selection(args.seleccion)
        except (ValueError, OSError, RecursionError) as error:
            parser.error(f"{str(args.seleccion)!r}: {error}")
    result, scopes, doubts = automatic_comparison(*reviews, LocalGit(args.repo))
    path = args.generar_decisiones or args.aplicar_decisiones
    if path is not None:
        try:
            if args.generar_decisiones is not None:
                template = decision_template(result, reviews, doubts)
                review_diff.save_preview(path, review_diff.json_bytes(template))
            else:
                decisions = decisions_for_pair(result, reviews, doubts, path)
                result = apply_decisions(result, reviews, scopes, doubts, decisions)
        except (OSError, ValueError, RecursionError) as error:
            parser.error(f"{str(path)!r}: {error}")
    if args.format == "json":
        sys.stdout.buffer.write(review_diff.json_bytes(result))
    elif args.format == "markdown":
        print(markdown_text(result))
    else:
        print(terminal_text(result))
    return exit_code(result, args.ci)
