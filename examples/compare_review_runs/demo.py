#!/usr/bin/env python3
"""Generate two saved reviews with a local double and compare them."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from evals.compare_review_runs.fixtures import build_cases, git_fixture, response_for, rewritten_pair
import review_diff


REPORT = "report final.py"
HELPER = "helper.py"
BODY = "def total():\n    subtotal = 0\n    return subtotal\n"
CRITERIA = ["Check how the report computes its total."]
IMPACT = "Review the initialization of subtotal."


def simulated_review(repo, directory, base, candidate, files, observations):
    materials = review_diff.prepare(repo, base, candidate, files, CRITERIA)

    def simulated_reviewer(workspace, response, prompt, log, *, on_invoke, **settings):
        on_invoke()
        response.write_bytes(review_diff.json_bytes(response_for(materials, observations)))
        return {"estado": "finalizada", "codigo_salida": 0, "invocaciones": 1,
                "procedencia": "doble_local", "comando": ["simulated-reviewer"]}

    with patch.object(review_diff, "invoke_reviewer", side_effect=simulated_reviewer):
        result = review_diff.run_review(materials, directory)
    if result["estado"] != "informe_disponible":
        raise ValueError(f"El doble no generó un informe: {result.get('detalle', result['estado'])}")


def compare(repo, earlier, later, output_format, *extra):
    command = [sys.executable, "-B", str(PROJECT / "compare_review_runs.py"), "--repo", str(repo),
               "--anterior", str(earlier), "--posterior", str(later), "--format", output_format, *extra]
    return subprocess.run(command, check=False).returncode


def demo(root, output_format):
    root.mkdir()
    repo = root / "repo.git"
    commits = git_fixture(repo, [({}, None), ({REPORT: BODY}, 1), ({REPORT: "# Daily report\n" + BODY}, 2)])
    old, new = root / "first", root / "second"
    simulated_review(repo, old, commits[1], commits[2], [REPORT], [(REPORT, 2, IMPACT)])
    simulated_review(repo, new, commits[1], commits[3], [REPORT], [(REPORT, 3, IMPACT)])
    if output_format == "text":
        print("Demo sintética. Se usó un revisor simulado local.", flush=True)
    return compare(repo, old, new, output_format)


def transitions(root):
    root.mkdir()
    repo = root / "repo.git"
    commits = git_fixture(repo, [({}, None), ({REPORT: BODY, HELPER: "flag = False\n"}, 1),
                                 ({REPORT: BODY, HELPER: "flag = True\n"}, 2),
                                 ({REPORT: "# Daily report\n" + BODY, HELPER: "flag = True\n"}, 3)])
    first, second, third = (root / label for label in ("first", "second", "third"))
    simulated_review(repo, first, commits[1], commits[2], [REPORT], [(REPORT, 2, IMPACT)])
    simulated_review(repo, second, commits[1], commits[3], [HELPER], [])
    simulated_review(repo, third, commits[1], commits[4], [REPORT], [(REPORT, 3, IMPACT)])
    print("Demo sintética. Se usó un revisor simulado local.", flush=True)
    for left, right in ((first, second), (second, third), (first, third)):
        print(f"\n{left.name} → {right.name}", flush=True)
        code = compare(repo, left, right, "text")
        if code:
            return code
    return 0


def history_demo(root, output_format):
    root = root.resolve()
    root.mkdir()
    repo = root / "repo.git"
    daily, renamed, quarterly = "cálculo diario.py", "resumen diario.py", "totales trimestrales.py"
    quarter_source = "def trimestral():\n    meses = 2\n    return meses\n"
    shifted = "# Cálculo diario\n" + BODY
    commits = git_fixture(repo, [({}, None), ({daily: BODY, quarterly: quarter_source}, 1),
                                 ({daily: shifted, quarterly: quarter_source}, 2),
                                 ({renamed: shifted, quarterly: quarter_source}, 3)])
    common = "El subtotal siempre empieza en cero."
    gap = (quarterly, 2, "El cálculo trimestral solo cuenta dos meses.")
    directories = [root / label for label in ("first", "second", "third")]
    samples = ((commits[2], [daily, quarterly], [(daily, 2, common), gap]),
               (commits[3], [daily], [(daily, 3, common)]),
               (commits[4], [renamed, quarterly], [(renamed, 3, common), gap]))
    for directory, (candidate, files, observations) in zip(directories, samples, strict=True):
        simulated_review(repo, directory, commits[1], candidate, files, observations)
    if output_format == "text":
        print("Demo sintética. Se usó un revisor simulado local.", flush=True)
    command = [sys.executable, "-B", str(PROJECT / "compare_review_history.py"),
               "--repo", str(repo), "--format", output_format, *directories]
    return subprocess.run(command, check=False).returncode


def manual_decisions(root):
    case = rewritten_pair()
    other = rewritten_pair()
    other["id"] = "otra-revision"
    other["later"]["findings"].append(["media.py", 5, "El límite puede truncar la salida."])
    root = root.resolve()
    repo = build_cases(root, [case, other])
    old, new = (root / case["id"] / side for side in ("older", "later"))
    path = root / "decisiones.json"

    print("1. Comparar y generar las decisiones pendientes", flush=True)
    code = compare(repo, old, new, "text", "--ci", "--generar-decisiones", str(path))
    print(f"--ci → {code}", flush=True)
    if code != 2 or not path.is_file():
        return 1

    print("\n2. Leer las citas y editar dos campos de decisiones.json")
    document = json.loads(path.read_bytes())
    for row in document["hallazgos_indeterminados"]:
        hit = row["hallazgo"]
        print(f'  {row["revision"]}: {hit["archivo"]}:{hit["linea"]} · {hit["evidencia"].strip()}')
    decision, = document["decisiones"]
    edit = {"decision": "misma",
            "justificacion": "Las dos citas dividen por el mismo parámetro renombrado, sin validar que sea distinto de cero."}
    print(json.dumps(edit, ensure_ascii=False, indent=2))
    decision.update(edit)
    path.write_bytes(review_diff.json_bytes(document))

    print("\n3. Reabrir los informes y aplicar la decisión", flush=True)
    code = compare(repo, old, new, "text", "--ci", "--aplicar-decisiones", str(path))
    print(f"--ci → {code}", flush=True)
    if code != 0:
        return 1

    print("\n4. Intentar aplicar la decisión con un informe posterior diferente", flush=True)
    code = compare(repo, old, root / other["id"] / "later", "text", "--ci", "--aplicar-decisiones", str(path))
    print(f"--ci → {code}", flush=True)
    return int(code != 2)


def pr_summary(root, output_format):
    case = rewritten_pair()
    quarterly = "cálculo trimestral.py"
    for role in ("older", "later"):
        case[role]["files"][quarterly] = "MESES = 2\n"
    case["later"]["selected"] = ["media.py"]
    case["later"]["findings"].append(["media.py", 5, "El límite puede truncar la salida."])
    repo = build_cases(root.resolve(), [case])
    old, new = (repo.parent / case["id"] / side for side in ("older", "later"))
    return compare(repo, old, new, output_format)


def discovery_collection(root, report, helper, *, consecutive_diffs=False):
    root.mkdir()
    repo = root / "repo.git"
    archive = root / "revisiones guardadas"
    archive.mkdir()
    shifted = "# Daily report\n" + BODY
    commits = git_fixture(repo, [({}, None), ({report: BODY, helper: "flag = False\n"}, 1),
                                 ({report: shifted, helper: "flag = True\n"}, 2)])
    base = commits[2] if consecutive_diffs else commits[1]
    simulated_review(repo, archive / "inicial", commits[1], commits[2], [report], [])
    simulated_review(repo, archive / "cálculo", base, commits[3], [report],
                     [(report, 3, "El subtotal siempre empieza en cero.")])
    simulated_review(repo, archive / "auxiliar", base, commits[3], [helper], [])
    return repo, archive, commits


def search_demo(root):
    root = root.resolve()
    repo, archive, commits = discovery_collection(root, REPORT, HELPER)

    chosen = []
    print("Revisiones sintéticas de dos commits consecutivos.")
    for candidate in (commits[2], commits[3]):
        command = [sys.executable, "-B", str(PROJECT / "find_review_runs.py"), "--root", str(archive),
                   "--candidate", candidate, "--format", "json"]
        rows = json.loads(subprocess.check_output(command))["registros"]
        print(f"Candidato {candidate} · ubicaciones: {len(rows)}")
        for row in rows:
            print(f'  {Path(row["directorio"]).relative_to(root)} · selección: {", ".join(row["archivos"])}')
        selected, = [row for row in rows if REPORT in row["archivos"]]
        chosen.append(selected["directorio"])
    print(f"Comparo las dos revisiones que seleccionaron {REPORT}.\n", flush=True)
    return compare(repo, *chosen, "markdown")


def inventory_demo(root):
    report = "src/informe final.py"
    repo, archive, _ = discovery_collection(root.resolve(), report, "tests/informe final.py", consecutive_diffs=True)
    command = [sys.executable, "-B", str(PROJECT / "find_review_runs.py"), "--root", str(archive), "--inventory"]
    print("Colección sintética de un revisor simulado. Inventario sin indicar SHA:", flush=True)
    subprocess.run(command, check=True)
    print(f"\nSelección exacta de {report} con informe disponible:", flush=True)
    output = subprocess.check_output([*command, "--selected-path", report, "--status", "informe_disponible",
                                      "--format", "json"])
    older, later = json.loads(output)["registros"]
    if older["commit_base"] == later["commit_candidato"]:
        older, later = later, older
    if older["commit_candidato"] != later["commit_base"]:
        raise ValueError("Las ubicaciones elegidas no corresponden a dos diffs consecutivos")
    for row in (older, later):
        print(f'  {Path(row["directorio"]).relative_to(archive)} · {row["commit_candidato"]} · '
              f'hallazgos: {row["hallazgos"]}')
    print("\nComparación de las dos ubicaciones en orden base → candidato:", flush=True)
    return compare(repo, older["directorio"], later["directorio"], "markdown")


def selection_demo(root):
    root = root.resolve()
    report = "src/informe final.py"
    case = {"id": "revisiones guardadas",
            "older": {"files": {report: "subtotal = 1\n"}, "findings": []},
            "later": {"files": {report: "subtotal = 0\n"},
                      "findings": [(report, 1, "El subtotal siempre empieza en cero.")]}}
    repo = build_cases(root, [case])
    inventory, plan = root / "inventario.json", root / "pareja.json"
    cli = [sys.executable, "-B"]
    output = subprocess.check_output([*cli, PROJECT / "find_review_runs.py", "--root", root / case["id"],
                                      "--inventory", "--selected-path", report, "--status", "informe_disponible",
                                      "--format", "json"])
    inventory.write_bytes(output)
    print(f"Inventario sintético filtrado por {report}. Ubicaciones disponibles:")
    for row in json.loads(output)["registros"]:
        print(f'  {Path(row["directorio"]).relative_to(inventory.parent)} · {row["commit_candidato"]} · '
              f'hallazgos: {row["hallazgos"]}')
    print("\nElijo anterior = revisiones guardadas/older y posterior = revisiones guardadas/later.", flush=True)
    subprocess.run([*cli, PROJECT / "select_review_runs.py", "--inventario", inventory,
                    "--anterior", "revisiones guardadas/older", "--posterior", "revisiones guardadas/later",
                    "--guardar", plan], check=True)
    entries = json.loads(plan.read_bytes())["revisiones"]
    print("Huellas de los informes guardadas en el plan:")
    for role, entry in entries.items():
        print(f'  {role} · {entry["huella"]}')
    print("\nReabro pareja.json para obtener el Markdown:", flush=True)
    return subprocess.run([*cli, PROJECT / "compare_review_runs.py", "--repo", repo,
                           "--seleccion", plan, "--format", "markdown"]).returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Keep the fixture and reports in a new directory")
    parser.add_argument("--format", choices=("text", "json", "markdown"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--transitions", action="store_true", help="Also try successive changes in review scope")
    mode.add_argument("--decisiones", action="store_true", help="Muestra cómo resolver una pareja indeterminada")
    mode.add_argument("--historial", action="store_true", help="Sigue hallazgos a través de tres informes")
    mode.add_argument("--resumen-pr", action="store_true", help="Muestra un resumen Markdown para una PR")
    mode.add_argument("--buscar", action="store_true", help="Busca por candidato y compara dos registros encontrados")
    mode.add_argument("--inventario", action="store_true", help="Descubre revisiones por archivo y compara dos informes")
    mode.add_argument("--seleccion", action="store_true", help="Elige dos ubicaciones y reabre la pareja guardada")
    args = parser.parse_args(argv)
    if args.format is None:
        args.format = "markdown" if args.resumen_pr else "text"
    if args.transitions and args.format != "text":
        parser.error("--transitions produces text; use --output to compare the saved reports as JSON")
    if args.decisiones and args.format != "text":
        parser.error("--decisiones muestra el recorrido en texto")
    if args.historial and args.format == "markdown":
        parser.error("--historial admite texto y JSON")
    if args.buscar and args.format != "text":
        parser.error("--buscar muestra el recorrido en texto con un resumen Markdown")
    if args.inventario and args.format != "text":
        parser.error("--inventario muestra el recorrido en texto con un resumen Markdown")
    if args.seleccion and args.format != "text":
        parser.error("--seleccion muestra el recorrido en texto con un resumen Markdown")

    def run(root):
        if args.seleccion:
            return selection_demo(root)
        if args.inventario:
            return inventory_demo(root)
        if args.buscar:
            return search_demo(root)
        if args.historial:
            return history_demo(root, args.format)
        if args.decisiones:
            return manual_decisions(root)
        if args.resumen_pr:
            return pr_summary(root, args.format)
        return transitions(root) if args.transitions else demo(root, args.format)

    if args.output is not None:
        return run(args.output)
    with tempfile.TemporaryDirectory(prefix="cro-compare-demo-") as directory:
        return run(Path(directory) / "fixture")


if __name__ == "__main__":
    raise SystemExit(main())
