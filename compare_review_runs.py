#!/usr/bin/env python3
"""Compara dos informes guardados usando solo los registros y objetos Git locales."""

import argparse
import ast
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cached_property
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unicodedata

from case_evidence import digest, parse_json, require
from project_plan_continuation import regular_bytes, utf8
import review_diff


SIDES = {"base": "commit_base", "candidato": "commit_candidato", "snapshot": "commit_snapshot"}
MODES = {b"100644", b"100755"}
BUCKETS = ("en_ambas", "solo_posterior", "no_observados_en_posterior", "indeterminados")


@dataclass
class Review:
    state: str
    error: str | None = None
    materials: dict | None = None
    findings: list | None = None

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
                       archivos=list(self.files), criterios=self.materials["criterios"])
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


def read_review(directory):
    """Leer el contrato compartido por los informes reales y los fixtures del evaluador."""
    state = "ilegible"
    try:
        record = parse_json(regular_bytes(directory / "resultado.json", 4 * review_diff.MAX_RESPONSE))
        require(isinstance(record, dict), "Resultado inválido")
        state = record.get("estado")
        require(state == "informe_disponible", "El registro no contiene un informe finalizado")
        version = record.get("version_registro", 1)
        require(type(version) is int and version in (1, 2), "Versión de registro desconocida")
        reviewer = record.get("revisor")
        require(isinstance(reviewer, dict) and reviewer.get("estado") == "finalizada"
                and type(reviewer.get("codigo_salida")) is int and reviewer["codigo_salida"] == 0
                and not reviewer.get("error_registro"), "Fallo técnico del revisor")
        synthetic = reviewer.get("procedencia") == "fixture_sintetico"
        require(type(reviewer.get("invocaciones")) is int and reviewer["invocaciones"] == (0 if synthetic else 1),
                "Presupuesto de invocaciones incoherente")
        if not synthetic:
            reservation = parse_json(regular_bytes(directory / "reserva.json", 4096))
            require(isinstance(reservation, dict) and type(reservation.get("max_invocaciones")) is int
                    and reservation["max_invocaciones"] == 1, "Reserva de invocación inválida")
        materials = parse_json(regular_bytes(directory / "materiales.json", review_diff.MAX_MATERIALS))
        validate_materials(materials)
        response = review_diff.validate_response(
            regular_bytes(directory / "revisor/respuesta_original.json", review_diff.MAX_RESPONSE), materials)
        require(json.dumps(record.get("respuesta"), sort_keys=True) == json.dumps(response, sort_keys=True),
                "Respuesta archivada inconsistente")
        return Review(state, materials=materials, findings=response["hallazgos"])
    except (OSError, ValueError, RecursionError) as error:
        return Review(state if isinstance(state, str) else "ilegible", str(error))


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

    def tree_changes(self, old, new, *options):
        return self.query("diff-tree", "-r", "--raw", "--no-abbrev", "--no-commit-id", "-z",
                          "--no-relative", "--no-ext-diff", "--no-textconv", *options, old, new, "--")

    def renames(self, old, new):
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
        if len(remaining_old) == len(remaining_new) == 1:
            raw = self.tree_changes(old, new, "--find-renames=50%", "-l200")
            fields = iter(raw.split(b"\0")[:-1])
            for header, path in zip(fields, fields):
                if not header.split()[-1].startswith(b"R"):
                    continue
                old_name = path.decode("utf-8", "surrogateescape")
                new_name = next(fields).decode("utf-8", "surrogateescape")
                if old_name in remaining_old and new_name in remaining_new:
                    links[old_name] = new_name, "renombre_git_con_edicion_unico"
                    break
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
                    renamed = git.renames(old_commit, new_commit)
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
    def __init__(self, source):
        self.blob = source["blob"]
        self.text = source["texto"]
        self.lines = review_diff.source_lines(self.text)
        self.windows = {}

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


def python_context(tree, line):
    """Localizar el contexto léxico y las ramas que contienen la línea citada."""
    location = []
    node = tree
    while True:
        children = [(field, child) for field, values in ast.iter_fields(node) if isinstance(values, list)
                    for child in values if isinstance(child, (ast.stmt, ast.ExceptHandler))
                    and child.lineno <= line <= child.end_lineno]
        if not children:
            return tuple(location)
        field, child = children[0]
        kind = type(node).__name__
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            location.append((kind, node.name, field))
        elif isinstance(node, (ast.If, ast.While)):
            location.append((kind, ast.dump(node.test), field))
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            location.append((kind, ast.dump(node.target), ast.dump(node.iter), field))
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            location.append((kind, tuple(ast.dump(item) for item in node.items), field))
        elif isinstance(node, (ast.Try, ast.TryStar)):
            location.append((kind, field))
        elif isinstance(node, ast.ExceptHandler):
            location.append((kind, ast.dump(node.type) if node.type is not None else "", field))
        node = child


def literal_context(old, new, old_index, new_index):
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
    if unique:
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


def line_reason(old, new, old_index, new_index, *, python):
    """Exigir línea literal, contexto inequívoco y rama léxica compatible."""
    if old.lines[old_index] != new.lines[new_index]:
        return None
    if old.blob == new.blob:
        return "blob_identico_misma_linea" if old_index == new_index else None
    reason = literal_context(old, new, old_index, new_index)
    if reason and python and (old.syntax is not None or new.syntax is not None):
        if old.syntax is None or new.syntax is None:
            return None
        if python_context(old.syntax, old_index + 1) != python_context(new.syntax, new_index + 1):
            return None
    return reason


def claim(finding):
    return tuple(" ".join(unicodedata.normalize("NFC", finding[field]).split())
                 for field in ("impacto", "comprobacion"))


def findings_graph(older, later, links):
    matches, doubts = {}, {}
    sources = {}
    later_by_file = defaultdict(list)
    for index, finding in enumerate(later.findings):
        later_by_file[finding["lado"], finding["archivo"]].append((index, finding, claim(finding)))

    def index_source(source):
        if source["blob"] not in sources:
            sources[source["blob"]] = SourceIndex(source)
        return sources[source["blob"]]

    for old_index, left in enumerate(older.findings):
        side, path = left["lado"], left["archivo"]
        route = links.get((side, path))
        if route is None:
            continue
        new_path, route_reason = route
        old_source = index_source(older.files[path][side])
        new_source = index_source(later.files[new_path][side])
        old_claim = claim(left)
        for new_index, right, new_claim in later_by_file[side, new_path]:
            pair = old_index, new_index
            location = line_reason(old_source, new_source, left["linea"] - 1, right["linea"] - 1,
                                   python=path.endswith(".py") and new_path.endswith(".py"))
            same_claim = old_claim == new_claim
            if same_claim and location:
                matches[pair] = [route_reason, location, "mismo_impacto_y_comprobacion"]
            elif location:
                doubts[pair] = "mensaje_distinto_en_misma_linea"
            elif same_claim:
                doubts[pair] = "ubicacion_no_confirmada"
    return matches, doubts


def compare(older, later, git):
    result = {"version": 1, "estado": "completa", "anterior": older.summary(), "posterior": later.summary(),
              "alcance": None, **{name: [] for name in BUCKETS}}

    def finding(review, index):
        return {"indice": index + 1, **review.findings[index]}

    def unsure(side, review, index, reasons, alternatives=()):
        result["indeterminados"].append({"revision": side, "hallazgo": finding(review, index),
                                         "motivos": reasons, "alternativas": list(alternatives)})

    if older.findings is None or later.findings is None:
        result["estado"] = "incompleta"
        for side, review in (("anterior", older), ("posterior", later)):
            for index in range(len(review.findings or [])):
                unsure(side, review, index, ["falta_informe_completo"])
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
        for axis, (name, review, scope, bucket) in enumerate((
                ("anterior", older, old_scope, "no_observados_en_posterior"),
                ("posterior", later, new_scope, "solo_posterior"))):
            matched = {pair[axis] for pair in paired}
            for index, item in enumerate(review.findings):
                if index in matched:
                    continue
                why = scope[item["lado"], item["archivo"]]
                reasons = set() if why == "en_alcance" else {why}
                if removed or added:
                    reasons.add("criterios_distintos")
                alternatives = sorted({pair[1-axis] + 1 for pair in doubts if pair[axis] == index})
                reasons.update(reason for pair, reason in doubts.items() if pair[axis] == index)
                if reasons:
                    unsure(name, review, index, sorted(reasons), alternatives)
                else:
                    result[bucket].append(finding(review, index))
    result["recuentos"] = {name: len(result[name]) for name in BUCKETS}
    return result


def terminal_text(result):
    def location(item):
        return f'#{item["indice"]} {item["archivo"]!r}:{item["linea"]} ({item["lado"]})'

    lines = [f'Comparación {result["estado"]}']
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."),
                        help="Repositorio local con los commits (predeterminado: .)")
    parser.add_argument("--anterior", required=True, type=Path, help="Directorio del informe anterior")
    parser.add_argument("--posterior", required=True, type=Path, help="Directorio del informe posterior")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="Formato de salida")
    parser.add_argument("--ci", action="store_true",
                        help="Salida 1 si hay hallazgos solo posteriores y 2 ante incertidumbre o alcance distinto")
    args = parser.parse_args(argv)
    result = compare(read_review(args.anterior), read_review(args.posterior), LocalGit(args.repo))
    if args.format == "json":
        sys.stdout.buffer.write(review_diff.json_bytes(result))
    else:
        print(terminal_text(result))
    return exit_code(result, args.ci)


if __name__ == "__main__":
    raise SystemExit(main())
