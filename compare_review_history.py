#!/usr/bin/env python3
"""Reconstruye trayectorias de hallazgos entre revisiones locales consecutivas."""

import argparse
from collections import Counter
from functools import lru_cache
from pathlib import Path
import sys

from case_evidence import require
import compare_review_runs as pairs
from review_diff import json_bytes


class HistoryGit(pairs.LocalGit):
    """Reusar árboles consultados con los mismos filtros en pasos vecinos."""

    def __init__(self, repo):
        super().__init__(repo)
        self.saved_tree = lru_cache(maxsize=32)(super().tree)

    def tree(self, commit, paths):
        return self.saved_tree(commit, tuple(sorted(paths)))


def read_series(directories):
    reviews = []
    for number, path in enumerate(directories, 1):
        try:
            review = pairs.read_review(path)
            require(review.findings is not None or review.incomplete_detail is not None,
                    review.error or "Informe inválido")
            # Comprobar que los campos leídos se pueden publicar como UTF-8.
            json_bytes([review.summary(), review.findings, review.incomplete_detail])
        except (OSError, ValueError, TypeError, RecursionError) as error:
            raise ValueError(f"R{number} {str(path)!r}: {error}") from error
        reviews.append(review)
    return reviews


def revision_record(number, review):
    hits = review.findings or []
    hashes = [pairs.finding_digest(hit) for hit in hits]
    totals, seen = Counter(hashes), Counter()
    observations = []
    for index, (hit, fingerprint) in enumerate(zip(hits, hashes, strict=True), 1):
        seen[fingerprint] += 1
        observations.append({"id": f"R{number}:{fingerprint}:{seen[fingerprint]}",
                             "revision": number, "indice": index, **hit,
                             "indistinguible": totals[fingerprint] > 1})
    summary = review.summary()
    if review.incomplete_detail is not None:
        summary["detalle"] = review.incomplete_detail
    return {"numero": number, "huella": review.fingerprint, **summary, "observaciones": observations}


def connect_step(number, older, later, result):
    """Registrar el enlace o el motivo de su ausencia en cada extremo del paso."""
    outgoing, starts, ends = {}, {}, {}
    for pair in result["en_ambas"]:
        left = older[pair["anterior"]["indice"] - 1]
        right = later[pair["posterior"]["indice"] - 1]
        edge = {"transicion": number, "desde": left["id"], "hasta": right["id"],
                "motivos": pair["motivos"], "procedencia": pair.get("procedencia", "automatica")}
        if "justificacion" in pair:
            edge["justificacion"] = pair["justificacion"]
        outgoing[left["id"]] = edge
    for bucket, observations, limits in (("no_observados_en_posterior", older, ends),
                                         ("solo_posterior", later, starts)):
        for hit in result[bucket]:
            limits[observations[hit["indice"] - 1]["id"]] = {
                "transicion": number, "clasificacion": bucket, "motivos": [], "alternativas": []}
    for row in result["indeterminados"]:
        if row["revision"] == "anterior":
            observations, opposite, limits = older, later, ends
        else:
            observations, opposite, limits = later, older, starts
        limits[observations[row["hallazgo"]["indice"] - 1]["id"]] = {
            "transicion": number, "clasificacion": "indeterminado", "motivos": row["motivos"],
            "alternativas": [opposite[index - 1]["id"] for index in row["alternativas"]]}
    return outgoing, starts, ends


def separate_indistinguishable(decisions, older, later):
    supported, suspended = {}, []
    for (left, right), decision in sorted(decisions.items()):
        before, after = older[left - 1], later[right - 1]
        if before["indistinguible"] or after["indistinguible"]:
            suspended.append({"desde": before["id"], "hasta": after["id"], "decision": decision["decision"],
                              "procedencia": decision["procedencia"], "justificacion": decision["justificacion"],
                              "motivo": "observaciones_indistinguibles"})
        else:
            supported[left, right] = decision
    return supported, suspended


def history(reviews, git, decision_paths):
    revisions = [revision_record(number, review) for number, review in enumerate(reviews, 1)]
    transitions = []
    outgoing, starts, ends = {}, {}, {}
    for number, (older, later) in enumerate(zip(reviews, reviews[1:]), 1):
        reviews_in_step = older, later
        before, after = (revisions[index]["observaciones"] for index in (number - 1, number))
        automatic, scopes, doubts = pairs.automatic_comparison(older, later, git)
        path = decision_paths.get(number)
        result = for_tracks = automatic
        suspended = []
        if path is not None:
            try:
                decisions = pairs.decisions_for_pair(automatic, reviews_in_step, doubts, path)
            except (OSError, ValueError, RecursionError) as error:
                raise ValueError(f"Transición R{number} → R{number + 1}, decisiones {str(path)!r}: {error}") from error
            result = pairs.apply_decisions(automatic, reviews_in_step, scopes, doubts, decisions)
            supported, suspended = separate_indistinguishable(decisions, before, after)
            # Suspender antes de clasificar conserva las alternativas que una
            # decisión basada en el ordinal habría eliminado.
            for_tracks = (pairs.apply_decisions(automatic, reviews_in_step, scopes, doubts, supported)
                          if suspended else result)
        step = {"numero": number, "anterior": number, "posterior": number + 1,
                "resultado": result, "decisiones_suspendidas": suspended}
        transitions.append(step)
        edges, entries, exits = connect_step(number, before, after, for_tracks)
        outgoing.update(edges)
        starts.update(entries)
        ends.update(exits)

    incoming = {edge["hasta"] for edge in outgoing.values()}
    trajectories = []
    for revision in revisions:
        for hit in revision["observaciones"]:
            first = hit["id"]
            if first in incoming:
                continue
            nodes, edges = [first], []
            last = first
            while last in outgoing:
                edge = outgoing[last]
                last = edge["hasta"]
                nodes.append(last)
                edges.append(edge)
            trajectories.append({"numero": len(trajectories) + 1, "observaciones": nodes, "enlaces": edges,
                                 "entrada": starts.get(first), "salida": ends.get(last)})
    return {"version": 1, "revisiones": revisions, "transiciones": transitions, "trayectorias": trajectories,
            "recuentos": {"revisiones": len(revisions), "transiciones": len(transitions),
                          "observaciones": sum(len(r["observaciones"]) for r in revisions),
                          "trayectorias": len(trajectories)}}


def terminal_text(result):
    observations = {hit["id"]: hit for revision in result["revisiones"] for hit in revision["observaciones"]}

    def location(hit):
        return f'R{hit["revision"]} #{hit["indice"]} {hit["archivo"]!r}:{hit["linea"]} ({hit["lado"]})'

    def step_name(number):
        return f"R{number} → R{number + 1}"

    def limit_text(limit):
        details = [step_name(limit["transicion"]), limit["clasificacion"], *limit["motivos"]]
        if limit["alternativas"]:
            alternatives = (observations[ref] for ref in limit["alternativas"])
            details.append("alternativas: " + "; ".join(f'{location(hit)} · {hit["impacto"]!r}'
                                                         for hit in alternatives))
        return " · ".join(details)

    counts = result["recuentos"]
    lines = [f'Historial · {counts["revisiones"]} revisiones · {counts["observaciones"]} observaciones']
    for row in result["revisiones"]:
        count = "desconocido" if row["hallazgos"] is None else row["hallazgos"]
        lines.append(f'R{row["numero"]} · {row["estado"]} · hallazgos: {count}')
        if row["detalle"]:
            lines.append(f'  Detalle: {row["detalle"]!r}')
    for step in result["transiciones"]:
        number, pair = step["numero"], step["resultado"]
        lines.append(f'\nTransición {step_name(number)}')
        scope = pair["alcance"]
        if scope is None:
            lines.append("  Alcance indeterminado · falta_informe_completo")
        else:
            for field in ("criterios_retirados", "criterios_añadidos"):
                for criterion in scope[field]:
                    lines.append(f"  {field}: {criterion!r}")
            for target, field in ((number + 1, "sin_equivalente_posterior"),
                                  (number, "sin_equivalente_anterior")):
                for item in scope[field]:
                    lines.append(f'  Sin cobertura equivalente en R{target}: {item["archivo"]!r}'
                                 f' ({item["lado"]}) · {item["motivo"]}')
        for decision in pair.get("decisiones_manuales", []):
            left, right = (decision["hallazgos"][side]["indice"] for side in pairs.REVISIONS)
            lines.append(f'  Decisión humana R{number} #{left} → R{number + 1} #{right} · {decision["decision"]}'
                         f' · {decision["justificacion"]!r} · duda automática: {decision["motivo_automatico"]}')
        if pair.get("decisiones_manuales"):
            for label, comparison in (("Automático", pair["automatico"]), ("Efectivo", pair)):
                counts_text = ", ".join(f"{key}={value}" for key, value in comparison["recuentos"].items())
                lines.append(f"  {label} · {counts_text}")
        for decision in step["decisiones_suspendidas"]:
            left, right = (location(observations[decision[key]]) for key in ("desde", "hasta"))
            lines.append(f'  Decisión suspendida para el historial · {left} → {right} · {decision["motivo"]}')
    for path in result["trayectorias"]:
        hits = [observations[ref] for ref in path["observaciones"]]
        span = " → ".join(f'R{hit["revision"]}' for hit in hits)
        lines.append(f'\nTrayectoria {path["numero"]} · {span}')
        if path["entrada"]:
            lines.append("  Sin enlace entrante · " + limit_text(path["entrada"]))
        for index, hit in enumerate(hits):
            if index:
                edge = path["enlaces"][index - 1]
                origin = "humano" if edge["procedencia"] == "humana" else "automático"
                lines.append(f'    Enlace {origin} · {", ".join(edge["motivos"])}')
            lines.append(f'  {location(hit)} · {hit["impacto"]!r}')
            if hit["indistinguible"]:
                lines.append("    Evidencia guardada idéntica a otra observación de esta revisión.")
        if path["salida"]:
            lines.append("  Sin enlace saliente · " + limit_text(path["salida"]))
    lines.append("\nLa ausencia de un enlace deja abierta la continuidad del hallazgo.")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."), help="Repositorio local con los commits")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="Formato de salida")
    parser.add_argument("--decisiones", nargs=2, action="append", default=[], metavar=("PASO", "ARCHIVO"),
                        help="Aplica un archivo de decisiones al paso PASO → PASO+1, desde 1. Repetible.")
    parser.add_argument("revisiones", type=Path, nargs="+", metavar="REVISION",
                        help="Directorios de tres o más informes, en el orden que quieres comparar")
    args = parser.parse_args(argv)
    paths = {}
    try:
        require(len(args.revisiones) >= 3, "Indica al menos tres revisiones en orden")
        for selector, path in args.decisiones:
            require(selector.isascii() and selector.isdecimal(), f"Paso de decisiones inválido: {selector!r}")
            step = int(selector)
            require(1 <= step < len(args.revisiones), f"Paso de decisiones fuera de rango: {step}")
            require(step not in paths, f"Transición R{step} → R{step + 1}: indica un solo archivo de decisiones")
            paths[step] = Path(path)
        result = history(read_series(args.revisiones), HistoryGit(args.repo), paths)
    except ValueError as error:
        parser.error(str(error))
    if args.format == "json":
        sys.stdout.buffer.write(json_bytes(result))
    else:
        print(terminal_text(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
