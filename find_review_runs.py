#!/usr/bin/env python3
"""Localiza revisiones de diff guardadas por candidato o inventaría una colección."""

import argparse
import json
import os
from pathlib import Path
import shlex
import sys

from case_evidence import parse_json, require
from compare_review_runs import MAX_RESULT_BYTES, read_review, valid_path, validate_materials
from project_plan_continuation import regular_bytes
import review_diff


def record_at(directory, names, *, inventory=False):
    """Reconocer el archivo de revisión, incluso si solo queda su resultado."""
    materials = "materiales.json" in names
    reviewer = "revisor" in names
    schema = "respuesta.schema.json" in names
    schema_and_prompt = schema and "instrucciones.txt" in names
    if "resultado.json" not in names:
        if materials and (reviewer or schema_and_prompt):
            raise ValueError("Falta resultado.json")
        return None

    # Planes y evaluaciones también guardan resultado.json. El esquema junto
    # al prompt justifica avisar si el límite impide comprobar la cabecera.
    record = None
    if not (materials or (reviewer and schema)):
        path = directory / "resultado.json"
        if not schema_and_prompt and path.lstat().st_size > MAX_RESULT_BYTES:
            return None
        record = parse_json(regular_bytes(path, MAX_RESULT_BYTES))
        if not isinstance(record, dict) or not {"respuesta", "revisor"} <= record.keys():
            return None

    review = read_review(directory)
    require(review.findings is not None or review.incomplete_detail is not None,
            review.error or "Registro de revisión inválido")
    data = review.materials
    if data is None and materials:
        data = parse_json(regular_bytes(directory / "materiales.json", review_diff.MAX_MATERIALS))
        validate_materials(data)
    if data is not None:
        if data.get("modo") == "snapshot":
            return None
        base, candidate = data["commit_base"], data["commit_candidato"]
        files = [entry["archivo"] for entry in data["archivos"]]
        origin = "materiales"
    else:
        if record is None:
            record = parse_json(regular_bytes(directory / "resultado.json", MAX_RESULT_BYTES))
        if "diff_local" in record:
            review_diff.validate_local_metadata(record["diff_local"])
            base, candidate = review_diff.local_comparison(record["diff_local"])
            require(base != candidate, "Diff con commits iguales")
            origin = "diff_local"
        else:
            require(inventory, "Faltan materiales y metadatos de diff para identificar el candidato")
            base = candidate = origin = None
        files = None
    row = {"directorio": str(directory), "commit_base": base, "commit_candidato": candidate,
           "estado": review.state, "archivos": files,
           "hallazgos": None if review.findings is None else len(review.findings)}
    if inventory:
        row["origen_candidato"] = origin
    return row


def records(root, issues, *, inventory):
    def walk_error(error):
        issues.append({"directorio": error.filename, "detalle": str(error)})

    for directory, children, files in os.walk(root, onerror=walk_error, followlinks=False):
        if ".git" in children:
            children.remove(".git")
        try:
            row = record_at(Path(directory), set(children).union(files), inventory=inventory)
        except (ValueError, OSError, RecursionError) as error:
            issues.append({"directorio": directory, "detalle": str(error)})
            continue
        if row is not None:
            yield row


def search(root, candidate=None, *, selected_path=None, status=None):
    matches, issues = [], []
    unclassified = 0
    for row in records(root, issues, inventory=candidate is None):
        if candidate is not None and row["commit_candidato"] != candidate:
            continue
        if status is not None and row["estado"] != status:
            continue
        files = row["archivos"]
        if selected_path is not None:
            if files is None:
                unclassified += 1
                continue
            if selected_path not in files:
                continue
        matches.append(row)

    query = {"candidato": candidate} if candidate is not None else {
        "filtros": {"ruta_seleccionada": selected_path, "estado": status},
        "sin_clasificar": unclassified}
    return {"version": 1, "estado": "incompleta" if issues or unclassified else "completa", **query,
            "registros": sorted(matches, key=lambda row: row["directorio"]),
            "incidencias": sorted(issues, key=lambda row: (row["directorio"], row["detalle"]))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Salida: 0 búsqueda completa, 1 búsqueda incompleta, 2 argumentos inválidos."))
    parser.add_argument("--root", required=True, type=Path, help="Carpeta donde buscar, incluido su propio registro")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--candidate", help="SHA completo del candidato")
    mode.add_argument("--inventory", action="store_true", help="Enumera ubicaciones sin conocer el candidato")
    parser.add_argument("--selected-path", metavar="RUTA", help="Inventario: ruta exacta en la selección archivada")
    parser.add_argument("--status", choices=("informe_disponible", "interrumpida", "fallo_tecnico"),
                        help="Inventario: estado archivado del informe")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    if args.candidate is not None and not review_diff.OID.fullmatch(args.candidate):
        parser.error("--candidate requiere un SHA hexadecimal en minúsculas de 40 o 64 caracteres")
    if not args.inventory and (args.selected_path is not None or args.status is not None):
        parser.error("--selected-path y --status requieren --inventory")
    if args.selected_path is not None:
        try:
            valid_path(args.selected_path)
        except ValueError as error:
            parser.error(f"--selected-path: {error}")
    try:
        root = args.root.resolve(strict=True)
        require(root.is_dir(), "La raíz no es un directorio")
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(f"--root {str(args.root)!r}: {error}")

    result = search(root, args.candidate, selected_path=args.selected_path, status=args.status)
    if args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        heading = (f'Inventario · consulta {result["estado"]}' if args.inventory
                   else f'Búsqueda {result["estado"]} · {args.candidate}')
        print(f'{heading} · ubicaciones: {len(result["registros"])}')
        for row in result["registros"]:
            count = "desconocido" if row["hallazgos"] is None else row["hallazgos"]
            selection = ("desconocida" if row["archivos"] is None else shlex.join(row["archivos"]))
            print(shlex.quote(row["directorio"]))
            if args.inventory:
                candidate = (f'{row["commit_candidato"]} ({row["origen_candidato"]})'
                             if row["commit_candidato"] else "desconocido")
                print(f'  Candidato {candidate}')
            base = row["commit_base"] or "desconocida"
            print(f'  Base {base} · {row["estado"]} · hallazgos: {count} · selección: {selection}')
    for issue in result["incidencias"]:
        print(f'Búsqueda incompleta en {issue["directorio"]!r}: {issue["detalle"]}', file=sys.stderr)
    if args.inventory and result["sin_clasificar"]:
        print(f'Ubicaciones sin clasificar para {args.selected_path!r} por selección desconocida: '
              f'{result["sin_clasificar"]}', file=sys.stderr)
    return int(result["estado"] == "incompleta")


if __name__ == "__main__":
    raise SystemExit(main())
