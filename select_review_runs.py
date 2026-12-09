#!/usr/bin/env python3
"""Guarda dos ubicaciones y sus roles a partir de un inventario JSON de revisiones de diff."""

import argparse
import os
from pathlib import Path
import shlex

from case_evidence import parse_json, require
from compare_review_runs import REVISIONS, selected_pair, selection_digest
from project_plan_continuation import regular_bytes
from review_diff import json_bytes, save_preview


def choose(inventory, locations):
    data = parse_json(regular_bytes(inventory, 32 * 1024 * 1024))
    require(isinstance(data, dict) and type(data.get("version")) is int and data["version"] == 1
            and isinstance(data.get("registros"), list) and isinstance(data.get("incidencias"), list)
            and type(data.get("sin_clasificar")) is int and data["sin_clasificar"] >= 0
            and isinstance(data.get("filtros"), dict) and set(data["filtros"]) == {"estado", "ruta_seleccionada"},
            "Se requiere el JSON de find_review_runs.py --inventory --format json")
    state = "incompleta" if data["incidencias"] or data["sin_clasificar"] else "completa"
    require(data.get("estado") == state, "El estado del inventario es incoherente con sus incidencias y filtros")
    require(locations["anterior"] != locations["posterior"], "Elige dos ubicaciones distintas")

    chosen = {}
    roles = {location: role for role, location in locations.items()}
    for row in data["registros"]:
        require(isinstance(row, dict) and isinstance(row.get("directorio"), str), "Fila sin directorio en el inventario")
        role = roles.get(row["directorio"])
        if role is not None:
            require(role not in chosen, f"{role}: ubicación duplicada en el inventario: {row['directorio']!r}")
            chosen[role] = row
    for role, location in locations.items():
        require(role in chosen, f"{role} {location!r}: no figura entre las coincidencias de la consulta {state}")
        row = chosen[role]
        require(row.get("estado") == "informe_disponible",
                f"{role} {location!r}: estado {row.get('estado')!r}, se necesita un informe disponible")
        require(isinstance(row.get("archivos"), list), f"{role} {location!r}: selección desconocida")

    _, entries = selected_pair(locations)
    for role, entry in entries.items():
        row = chosen[role]
        require(type(row.get("hallazgos")) is int and row.get("origen_candidato") == "materiales"
                and all(row.get(k) == v for k, v in entry.items() if k != "huella"),
                f"{role} {entry['directorio']!r}: el registro no coincide con los datos del inventario")
        filters = data["filtros"]
        require(filters["estado"] in (None, entry["estado"]) and
                (filters["ruta_seleccionada"] is None or filters["ruta_seleccionada"] in entry["archivos"]),
                f"{role}: la ubicación no satisface los filtros guardados del inventario")
    return {"version": 1, "estado_inventario": state, "revisiones": entries,
            "huella_seleccion": selection_digest(state, entries)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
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


if __name__ == "__main__":
    raise SystemExit(main())
