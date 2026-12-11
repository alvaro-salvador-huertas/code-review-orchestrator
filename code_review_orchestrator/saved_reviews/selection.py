"""Guarda dos ubicaciones y sus roles a partir de un inventario JSON de revisiones de diff."""

import argparse
import os
from pathlib import Path
import shlex

from case_evidence import parse_json, require
from .comparison import REPORT_STATES, REVISIONS, selected_pair, selection_digest, valid_path
from code_review_orchestrator.planning.continuation import regular_bytes
from code_review_orchestrator.diff_review.review_diff import MAX_FINDINGS, OID, json_bytes, save_preview


def inventory_directory(entry):
    require(isinstance(entry, dict) and isinstance(entry.get("directorio"), str),
            "Entrada sin directorio en el inventario")
    location = entry["directorio"]
    path = Path(location)
    # El inventario emite rutas absolutas desde su raíz resuelta. Compararlas
    # en esa forma evita contar dos veces una ubicación sin consultar el disco.
    require(path.is_absolute() and path.root == os.sep and str(path) == location and ".." not in path.parts,
            f"Directorio absoluto sin normalizar en el inventario: {location!r}")
    return location


def check_row(row, filters):
    """Comprobar el resumen de la fila sin volver a abrir su directorio."""
    location = inventory_directory(row)
    require({"commit_base", "commit_candidato", "origen_candidato", "archivos", "estado", "hallazgos"} <= row.keys(),
            f"Faltan campos en la fila del inventario: {location!r}")
    origin, files = row["origen_candidato"], row["archivos"]
    state, count = row["estado"], row["hallazgos"]
    require(state in REPORT_STATES and origin in ("materiales", "diff_local", None),
            f"Estado u origen inválido en el inventario: {location!r}")
    commits = row["commit_base"], row["commit_candidato"]
    if origin is None:
        require(commits == (None, None), f"Identidad sin origen en el inventario: {location!r}")
    else:
        require(all(isinstance(sha, str) and OID.fullmatch(sha) for sha in commits) and commits[0] != commits[1],
                f"Identidad inválida en el inventario: {location!r}")
    if origin == "materiales":
        require(isinstance(files, list) and 1 <= len(files) <= 3,
                f"Selección archivada inválida en el inventario: {location!r}")
        for path in files:
            valid_path(path)
        require(len(set(files)) == len(files), f"Archivo duplicado en la selección del inventario: {location!r}")
    else:
        require(files is None, f"Selección sin materiales en el inventario: {location!r}")
    if state == "informe_disponible":
        require(origin == "materiales" and type(count) is int and 0 <= count <= MAX_FINDINGS,
                f"Informe disponible sin selección o recuento válido en el inventario: {location!r}")
    else:
        require(count is None, f"Recuento de informe incompleto en el inventario: {location!r}")
    path = filters["ruta_seleccionada"]
    require(filters["estado"] in (None, state) and (path is None or files is not None and path in files),
            f"La ubicación no satisface los filtros del inventario: {location!r}")
    return location


def inventory_rows(inventory):
    data = parse_json(regular_bytes(inventory, 32 * 1024 * 1024))
    require(isinstance(data, dict) and type(data.get("version")) is int and data["version"] == 1
            and isinstance(data.get("registros"), list) and isinstance(data.get("incidencias"), list)
            and type(data.get("sin_clasificar")) is int and data["sin_clasificar"] >= 0
            and isinstance(data.get("filtros"), dict) and set(data["filtros"]) == {"estado", "ruta_seleccionada"},
            "Se requiere el JSON de python3 -m code_review_orchestrator inventory --inventory --format json")
    state = "incompleta" if data["incidencias"] or data["sin_clasificar"] else "completa"
    require(data.get("estado") == state, "El estado del inventario es incoherente con sus incidencias y filtros")
    filters = data["filtros"]
    require(filters["estado"] in (None, *REPORT_STATES), "Filtro de estado inválido en el inventario")
    if filters["ruta_seleccionada"] is not None:
        valid_path(filters["ruta_seleccionada"])
    require(not data["sin_clasificar"] or
            (filters["ruta_seleccionada"] is not None and filters["estado"] != "informe_disponible"),
            "El contador sin_clasificar no es compatible con los filtros del inventario")
    issues = set()
    for issue in data["incidencias"]:
        location = inventory_directory(issue)
        require(isinstance(issue.get("detalle"), str), f"Incidencia sin detalle en el inventario: {location!r}")
        issues.add(location)
    rows = {}
    for row in data["registros"]:
        location = check_row(row, filters)
        require(location not in issues, f"Ubicación con incidencia y fila verificada en el inventario: {location!r}")
        require(location not in rows, f"Ubicación duplicada en el inventario: {location!r}")
        rows[location] = row
    return state, rows


def choose(inventory, locations):
    state, rows = inventory_rows(inventory)
    require(locations["anterior"] != locations["posterior"], "Elige dos ubicaciones distintas")
    for role, location in locations.items():
        require(location in rows, f"{role} {location!r}: no figura entre las coincidencias de la consulta {state}")
        row = rows[location]
        require(row.get("estado") == "informe_disponible",
                f"{role} {location!r}: estado {row.get('estado')!r}, se necesita un informe disponible")

    _, entries = selected_pair(locations)
    for role, entry in entries.items():
        row = rows[entry["directorio"]]
        require(all(row[k] == v for k, v in entry.items() if k != "huella"),
                f"{role} {entry['directorio']!r}: el registro no coincide con los datos del inventario")
    return {"version": 1, "estado_inventario": state, "revisiones": entries,
            "huella_seleccion": selection_digest(state, entries)}


def main(argv=None, *, prog=None):
    parser = argparse.ArgumentParser(prog=prog, description=__doc__, epilog=(
        "Lee el inventario y los dos informes. Las ubicaciones relativas parten de la carpeta del inventario. "
        "Salida 0 si se guardó la pareja, 2 si se rechazó."))
    parser.add_argument("--inventario", type=Path, required=True, help="Inventario JSON guardado (solo lectura)")
    for role in REVISIONS:
        parser.add_argument("--" + role, type=Path, required=True, metavar="UBICACIÓN", help=f"Directorio {role} elegido")
    parser.add_argument("--guardar", type=Path, required=True, metavar="PLAN",
                        help="Archivo JSON nuevo, fuera de los dos registros seleccionados")
    args = parser.parse_args(argv)
    locations = {role: os.path.abspath(args.inventario.parent / getattr(args, role)) for role in REVISIONS}
    try:
        plan = choose(args.inventario, locations)
        destination = args.guardar.resolve()
        require(not any(destination.is_relative_to(location) for location in locations.values()),
                "Guarda el plan fuera de los dos registros seleccionados")
        save_preview(args.guardar, json_bytes(plan))
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))
    entries = plan["revisiones"]
    for role, row in entries.items():
        print(f'{role}: {shlex.quote(row["directorio"])}')
        print(f'  {row["commit_base"]} → {row["commit_candidato"]} · {row["estado"]} · '
              f'hallazgos: {row["hallazgos"]} · selección: {shlex.join(row["archivos"])}')
    if entries["anterior"]["huella"] == entries["posterior"]["huella"]:
        print("Ambas ubicaciones contienen la misma evidencia archivada.")
    print(f'Plan guardado en {str(args.guardar)!r} · consulta de inventario {plan["estado_inventario"]}')
    return 0
