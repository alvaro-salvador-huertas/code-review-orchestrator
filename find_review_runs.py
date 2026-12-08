#!/usr/bin/env python3
"""Busca directorios de revisiones de diff guardadas por el SHA completo del candidato."""

import argparse
import json
import os
from pathlib import Path
import shlex
import sys

from case_evidence import parse_json, require
from compare_review_runs import read_review, validate_materials
from project_plan_continuation import regular_bytes
import review_diff


def record_at(directory, names):
    """Reconocer el archivo de revisión, incluso si solo queda su resultado."""
    materials = "materiales.json" in names
    reviewer = "revisor" in names
    archive = materials or (reviewer and "respuesta.schema.json" in names)
    if "resultado.json" not in names:
        if materials and reviewer:
            raise ValueError("Falta resultado.json")
        return None

    # resultado.json también se usa en planes y evaluaciones. Sin los otros
    # artefactos, solo su cabecera puede identificar una revisión interrumpida.
    record = None
    if not archive:
        path = directory / "resultado.json"
        if path.lstat().st_size > 4 * review_diff.MAX_RESPONSE:
            return None
        record = parse_json(regular_bytes(path, 4 * review_diff.MAX_RESPONSE))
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
    else:
        if record is None:
            record = parse_json(regular_bytes(directory / "resultado.json", 4 * review_diff.MAX_RESPONSE))
        require("diff_local" in record, "Faltan materiales y metadatos de diff para identificar el candidato")
        review_diff.validate_local_metadata(record["diff_local"])
        base, candidate = review_diff.local_comparison(record["diff_local"])
        require(base != candidate, "Diff con commits iguales")
        files = None
    return {"directorio": str(directory), "commit_base": base, "commit_candidato": candidate,
            "estado": review.state, "archivos": files,
            "hallazgos": None if review.findings is None else len(review.findings)}


def search(root, candidate):
    matches, issues = [], []

    def walk_error(error):
        issues.append({"directorio": error.filename, "detalle": str(error)})

    for directory, children, files in os.walk(root, onerror=walk_error, followlinks=False):
        if ".git" in children:
            children.remove(".git")
        try:
            row = record_at(Path(directory), set(children).union(files))
            if row is not None and row["commit_candidato"] == candidate:
                matches.append(row)
        except (ValueError, OSError, RecursionError) as error:
            issues.append({"directorio": directory, "detalle": str(error)})

    return {"version": 1, "estado": "incompleta" if issues else "completa", "candidato": candidate,
            "registros": sorted(matches, key=lambda row: row["directorio"]),
            "incidencias": sorted(issues, key=lambda row: (row["directorio"], row["detalle"]))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        "Salida: 0 búsqueda completa, 1 búsqueda incompleta, 2 argumentos inválidos."))
    parser.add_argument("--root", required=True, type=Path, help="Carpeta donde buscar, incluido su propio registro")
    parser.add_argument("--candidate", required=True, help="SHA completo del candidato")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    if not review_diff.OID.fullmatch(args.candidate):
        parser.error("--candidate requiere un SHA hexadecimal en minúsculas de 40 o 64 caracteres")
    try:
        root = args.root.resolve(strict=True)
        require(root.is_dir(), "La raíz no es un directorio")
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(f"--root {str(args.root)!r}: {error}")

    result = search(root, args.candidate)
    if args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(f'Búsqueda {result["estado"]} · {args.candidate} · ubicaciones: {len(result["registros"])}')
        for row in result["registros"]:
            count = "desconocido" if row["hallazgos"] is None else row["hallazgos"]
            selection = ("desconocida" if row["archivos"] is None else shlex.join(row["archivos"]))
            print(shlex.quote(row["directorio"]))
            print(f'  Base {row["commit_base"]} · {row["estado"]} · hallazgos: {count} · selección: {selection}')
    for issue in result["incidencias"]:
        print(f'Búsqueda incompleta en {issue["directorio"]!r}: {issue["detalle"]}', file=sys.stderr)
    return int(bool(result["incidencias"]))


if __name__ == "__main__":
    raise SystemExit(main())
