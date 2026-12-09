#!/usr/bin/env python3
"""Localiza revisiones de diff guardadas por candidato o inventaría una colección."""

import argparse
import json
import os
from pathlib import Path
import shlex
import stat
import sys

from case_evidence import require
from compare_review_runs import MAX_RESULT_BYTES, REPORT_STATES, ReviewArchive, valid_path
import review_diff


def has_review_artifacts(directory, names):
    """Distinguir el archivo de ejecución del workspace que solo prepara materiales y esquema."""
    if {"materiales.json", "resultado.json"} <= names:
        return True
    prepared = bool(names & {"materiales.json", "respuesta.schema.json"})
    if prepared and names & {"instrucciones.txt", "reserva.json"}:
        return True
    reviewer = directory / "revisor"
    if "revisor" not in names or not stat.S_ISDIR(reviewer.lstat().st_mode):
        return False
    if prepared:
        return True
    # Los revisores de casos guardan respuesta_original.txt. El de diffs usa JSON.
    try:
        (reviewer / "respuesta_original.json").lstat()
    except FileNotFoundError:
        return False
    except PermissionError:
        # Un directorio puede permitir enumerar nombres sin permitir stat de sus hijos.
        try:
            with os.scandir(reviewer) as entries:
                return any(entry.name == "respuesta_original.json" for entry in entries)
        except PermissionError:
            return False  # os.walk registrará el error de enumeración.
    return True


def has_review_header(record):
    """Indicios de un intento, incluso cuando su cabecera ya no pasa la validación."""
    if not isinstance(record, dict):
        return False
    fields = record.keys()
    if {"respuesta", "revisor"} <= fields:
        return True
    agent = bool(fields & {"respuesta", "revisor"})
    review_metadata = bool(fields & {"revision_humana", "diff_local"})
    # Una evaluación también puede estar interrumpida y una propuesta puede contener diff_local.
    return (agent and (review_metadata or "version_registro" in fields)
            or record.get("estado") in REPORT_STATES and (review_metadata or "respuesta" in fields))


def record_at(directory, names, *, inventory=False):
    archive = ReviewArchive(directory)
    has_result = "resultado.json" in names
    if not has_review_artifacts(directory, names):
        if not has_result or (directory / "resultado.json").lstat().st_size > MAX_RESULT_BYTES:
            return None
        if not has_review_header(archive.result):
            return None

    has_materials = "materiales.json" in names
    if not has_result:
        if has_materials and archive.materials.get("modo") == "snapshot":
            return None
        raise ValueError("Falta resultado.json")

    review = archive.review()
    require(review.findings is not None or review.incomplete_detail is not None,
            review.error or "Registro de revisión inválido")
    local = None
    if "diff_local" in archive.result:
        metadata = archive.result["diff_local"]
        review_diff.validate_local_metadata(metadata)
        local = review_diff.local_comparison(metadata)
        require(local[0] != local[1], "Diff con commits iguales")
    if has_materials:
        data = archive.materials
        if data.get("modo") == "snapshot":
            require(local is None, "Los materiales de instantánea contradicen el diff_local del intento")
            return None
        base, candidate = data["commit_base"], data["commit_candidato"]
        require(local is None or local == (base, candidate), "diff_local no coincide con los materiales")
        files = [entry["archivo"] for entry in data["archivos"]]
        origin = "materiales"
    elif local is not None:
        base, candidate = local
        origin = "diff_local"
        files = None
    else:
        require(inventory, "Faltan materiales y metadatos de diff para identificar el candidato")
        base = candidate = origin = files = None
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
    parser.add_argument("--status", choices=REPORT_STATES,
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
