"""Commit fixtures and write the simulated static-review artifact format."""

import hashlib
import json
import subprocess

from case_evidence import digest
from process_environment import process_environment
from code_review_orchestrator.diff_review import review_diff


DEFAULT_CRITERIA = ["Check the report calculation."]


def rewritten_pair():
    path = "media.py"
    before = ("def media(a, b):\n"
              "    # Ancla del cálculo.\n"
              "    return a // b\n\n"
              "LIMITE = 10\n")
    after = before.replace("media(a, b)", "media(total, cantidad)").replace("a // b", "total // cantidad")
    return {
        "id": "reescritura",
        "older": {"files": {path: before}, "findings": [[path, 3, "La cantidad cero hace fallar la división."]]},
        "later": {"files": {path: after}, "findings": [[path, 3, "Un divisor nulo impide calcular la media."]]},
    }


def git_fixture(repo, trees):
    """Make distinct, reproducible commit objects in a single fast-import."""
    data = bytearray()

    def line(value):
        data.extend(value.encode("utf-8") + b"\n")

    def payload(value):
        encoded = value.encode("utf-8")
        line(f"data {len(encoded)}")
        data.extend(encoded + b"\n")

    for mark, (files, parent) in enumerate(trees, 1):
        line(f"commit refs/heads/input-{mark}")
        line(f"mark :{mark}")
        line("committer Comparison fixture <fixture@example.invalid> 946684800 +0000")
        payload(f"Comparison fixture {mark}\n")
        if parent is not None:
            line(f"from :{parent}")
        line("deleteall")
        for path, body in sorted(files.items()):
            line("M 100644 inline " + json.dumps(path, ensure_ascii=False))
            payload(body)
        line("")
    line("done")
    marks = repo.parent / (repo.name + ".marks")
    with process_environment() as environment:
        subprocess.run(["git", "init", "--quiet", "--bare", "--object-format=sha1", "--template=", repo],
                       check=True, capture_output=True, env=environment, timeout=10)
        subprocess.run(["git", "-C", repo, "fast-import", "--quiet", "--done", f"--export-marks={marks}"],
                       input=data, check=True, capture_output=True, env=environment, timeout=120)
    return {int(mark[1:]): sha for mark, sha in (line.split() for line in marks.read_text().splitlines())}


def source(text):
    if text is None:
        return None
    raw = text.encode("utf-8")
    blob = hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()
    return {"blob": blob, "sha256": digest(raw), "texto": text}


def materials_for(spec, candidate, base, base_files):
    candidate_files = spec["files"]
    snapshot = spec.get("snapshot", False)
    selected = spec.get("selected", sorted(candidate_files))
    result = {"version": 1, "archivos": [], "criterios": spec.get("criteria", DEFAULT_CRITERIA),
              "pruebas_ejecutadas": False}
    if snapshot:
        result.update(modo="snapshot", commit_snapshot=candidate)
    else:
        result.update(commit_base=base, commit_candidato=candidate)
    for name in selected:
        right = source(candidate_files.get(name))
        if snapshot:
            entry = {"archivo": name, "snapshot": right}
        else:
            left = source(base_files.get(name))
            entry = {"archivo": name, "base": left, "candidato": right,
                     "diff": review_diff.source_diff(name, left, right)}
        result["archivos"].append(entry)
    return result


def response_for(materials, annotations):
    sources = {entry["archivo"]: entry for entry in materials["archivos"]}
    hits = []
    for path, line, impact, *side in annotations:
        role = side[0] if side else ("snapshot" if materials.get("modo") == "snapshot" else "candidato")
        text = review_diff.source_lines(sources[path][role]["texto"])[line - 1]
        hits.append({"archivo": path, "lado": role, "linea": line, "evidencia": text, "impacto": impact,
                     "comprobacion": "Contrastar la expresión citada con el criterio."})
    return {"resumen": "Respuesta de fixture sintético, sin modelo.", "hallazgos": hits}


def write_review(directory, materials, annotations, *, incomplete=False):
    directory.mkdir(parents=True)
    if incomplete:
        raw = {"estado": "fallo_tecnico", "version_registro": 2, "respuesta": None,
               "revisor": {"estado": "error", "codigo_salida": 1, "invocaciones": 0}}
        (directory / "resultado.json").write_bytes(review_diff.json_bytes(raw))
        return
    result = response_for(materials, annotations)
    original = directory / "revisor/respuesta_original.json"
    original.parent.mkdir()
    record = {"estado": "informe_disponible", "version_registro": 2, "revision_humana": "pendiente",
              "pruebas_ejecutadas": False, "respuesta": result, "revisor": {
                  "estado": "finalizada", "codigo_salida": 0, "invocaciones": 0, "procedencia": "fixture_sintetico"}}
    for path, value in ((directory / "materiales.json", materials), (directory / "resultado.json", record),
                        (original, result), (directory / "respuesta.schema.json", review_diff.response_schema(materials))):
        path.write_bytes(review_diff.json_bytes(value))
    (directory / "instrucciones.txt").write_text(review_diff.review_prompt(materials), encoding="utf-8")


def build_cases(root, cases):
    """Batch the Git objects, then archive two simulated reports per case."""
    root.mkdir()
    repo = root / "repo.git"
    trees = []
    for case in cases:
        older, later = case["older"], case["later"]
        stem = len(trees) + 1
        trees.extend([(older.get("base_files", {}), None),
                      (older["files"], stem), (later["files"], stem + 1)])
    commits = git_fixture(repo, trees)
    for index, case in enumerate(cases):
        parent = root / case["id"]
        base = commits[3 * index + 1]
        for offset, label in enumerate(("older", "later"), 2):
            spec = case[label]
            head = commits[3 * index + offset]
            if label == "later" and case.get("missing_git"):
                head = "0" * len(head)
            materials = materials_for(spec, head, base, case["older"].get("base_files", {}))
            write_review(parent / label, materials, spec["findings"], incomplete=spec.get("incomplete", False))
    return repo
