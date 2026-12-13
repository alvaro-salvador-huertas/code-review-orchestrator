"""Version 1 of the frozen holdout format. No model or Git access."""

import hashlib
import json
import math
from pathlib import Path
import re


DATA = Path(__file__).with_name("data")
STUDIES = {
    "retrieval": ("reserve", ["B3-path", "B3", "B4", "B5", "pair"], ["B5_gate"]),
    "selective": ("independent", ["B5"], ["C0", "C1", "C2", "K", "L"]),
    "coverage": ("test", ["natural", "BM25", "B5", "turns", "greedy", "exact", "mmr"], []),
}
KINDS = {
    "retrieval": {"clear", "paraphrase", "broad", "absent", "ambiguous"},
    "selective": {"positive", "ambiguous", "absent", "over_budget", "general",
                  "insufficient", "interpretations", "incompatible"},
    "coverage": {"yes", "overflow", "absent"},
}
POSITIVE = {"clear", "paraphrase", "positive", "yes"}
SHARED = {"greedy": "turns", "exact": "turns", "mmr": "B5"}


class DataError(ValueError):
    """The document does not conform to the frozen schema."""


class IntegrityError(Exception):
    """The file does not match the digest in the manifest."""


def require(condition, message):
    if not condition:
        raise DataError(message)


def unique_object(items):
    result = dict(items)
    require(len(items) == len(result), "duplicate JSON key")
    return result


def finite_float(token):
    value = float(token)
    require(math.isfinite(value), "non-finite JSON number")
    return value


def decode(raw):
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                           parse_float=finite_float, parse_constant=finite_float)
    except ValueError as error:
        raise DataError(str(error)) from error
    require(isinstance(value, dict), "expected an object")
    return value


def check_spec(name, spec):
    split, methods, policies = STUDIES[name]
    require(isinstance(spec, dict), "missing study specification")
    require(spec.get("split") == split and spec.get("methods") == methods
            and spec.get("policies") == policies, "unexpected split or methods")
    for key in ("candidate_limit", "selection_limit", "observations", "projects", "families"):
        require(type(spec.get(key)) is int and spec[key] > 0, f"invalid {key}")
    require(spec["candidate_limit"] == (8 if name == "coverage" else 3)
            and spec["selection_limit"] == 3, "unexpected budget")
    for key, size in (("source_commit", 40), ("sha256", 64)):
        value = spec.get(key)
        require(isinstance(value, str) and len(value) == size and re.fullmatch("[a-f0-9]+", value),
                f"invalid {key}")


def check_row(name, row):
    coverage = name == "coverage"
    fields = {"id", "family", "project", "kind", "paths", "required", "rankings", "invalid"}
    fields |= {"selected", "parts", "extra", "feasible"} if coverage else {"emitted"}
    require(set(row) == fields, "unexpected or missing fields")
    for key in ("id", "family", "project", "kind"):
        require(isinstance(row[key], str) and row[key].strip(), f"invalid {key}")
    kind = row["kind"]
    require(kind in KINDS[name], "unknown query kind")
    paths = row["paths"]
    require(isinstance(paths, list) and all(
        isinstance(p, str) and re.fullmatch(r"[\w -]+(?:/[\w -]+)*\.(py|cpp|java)", p)
        for p in paths), "invalid synthetic path")
    require(paths == sorted(set(paths)), "duplicate or unordered inventory")
    require(not paths if kind == "incompatible" else len(paths) >= 3, "invalid inventory size")

    def indices(values):
        require(isinstance(values, list) and all(
            type(i) is int and 0 <= i < len(paths) for i in values), "invalid path index")
        require(len(set(values)) == len(values), "duplicate path")
        return set(values)

    gold = indices(row["required"])
    if kind in POSITIVE:
        require(1 <= len(gold) <= 3, "invalid positive target")
    elif kind in {"overflow", "broad"}:
        require(len(gold) > 3, "expected over-budget target")
    else:
        require(not gold, "unexpected target for negative")

    _, methods, policies = STUDIES[name]
    ranks = row["rankings"]
    require(isinstance(ranks, dict) and set(ranks) == set(methods) - SHARED.keys(),
            "missing or unknown ranking")
    limit = min(len(paths), 8 if coverage else 3)
    for pool in ranks.values():
        require(len(indices(pool)) == limit, "wrong candidate count")
    require(row["invalid"] == [], "incompatible recorded output")

    if coverage:
        require(ranks["natural"] == list(range(limit)), "expected natural order of paths")
        require(not indices(row["extra"]) & gold, "overlapping path labels")
        require(type(row["feasible"]) is bool and (kind in POSITIVE or not row["feasible"]),
                "invalid feasibility flag")
        require(isinstance(row["parts"], list) and row["parts"], "missing responsibilities")
        parts = [indices(part) for part in row["parts"]]
        require(set.union(*parts) == gold and (kind == "absent" or all(parts)),
                "inconsistent responsibility matrix")
        selected = row["selected"]
        require(isinstance(selected, dict) and set(selected) == set(methods), "missing selector")
        for method, paths_out in selected.items():
            pool = ranks[SHARED.get(method, method)]
            chosen = indices(paths_out)
            require(len(chosen) <= 3 and chosen <= set(pool), "invalid selection")
            if method in ranks:
                require(paths_out == pool[:3], "baseline must take the prefix")
            require(not gold or not gold <= chosen or row["feasible"], "infeasible success")
    else:
        sent = row["emitted"]
        require(isinstance(sent, dict) and set(sent) == set(policies), "missing policy")
        for policy, output in sent.items():
            chosen = indices(output)
            require(output == [i for i in ranks["B5"] if i in chosen], "invalid emission")
            if policy in {"K", "L"}:
                require(output == ranks["B5"][:len(output)], "expected a prefix")
        if name == "selective":
            require(sent["C1"] == ranks["B5"] and
                    sent["C2"] == (sent["C1"] if sent["C0"] else []), "inconsistent gate")


def load_study(name, spec, folder):
    check_spec(name, spec)
    raw = (folder / f"{name}.jsonl").read_bytes()
    if hashlib.sha256(raw).hexdigest() != spec["sha256"]:
        raise IntegrityError(f"{name} data failed SHA-256 verification")
    rows = {}
    projects = {}
    for number, line in enumerate(raw.splitlines(), 1):
        try:
            row = decode(line)
            check_row(name, row)
            uid = row["id"]
            require(uid not in rows, "duplicate observation")
            profile = row["family"], row["paths"]
            require(projects.setdefault(row["project"], profile) == profile,
                    "inconsistent project inventory or family")
            rows[uid] = row
        except DataError as error:
            raise DataError(f"{name}, line {number}: {error}") from error
    require(len(rows) == spec["observations"] and len(projects) == spec["projects"]
            and len({r["family"] for r in rows.values()}) == spec["families"],
            f"{name} counts disagree with manifest")
    require(any(r["kind"] in POSITIVE for r in rows.values()), "no positive queries")
    if name == "coverage":
        require(any(r["kind"] in POSITIVE and len(r["required"]) == 3 for r in rows.values()),
                "missing primary population")
    return list(rows.values())


def load(study=None, folder=DATA):
    try:
        manifest = decode((folder / "manifest.json").read_bytes())
    except DataError as error:
        raise DataError(f"manifest.json: {error}") from error
    require(type(manifest.get("version")) is int and manifest["version"] == 1, "unknown version")
    categories = manifest.get("categories")
    require(isinstance(categories, dict) and set(categories) == {"required", "extra", "irrelevant"}
            and all(isinstance(s, str) and s for s in categories.values()), "invalid categories")
    require(isinstance(manifest.get("scope"), str) and manifest["scope"], "missing scope")
    specs = manifest.get("studies")
    require(isinstance(specs, dict) and specs.keys() == STUDIES.keys(), "wrong study list")
    return {name: load_study(name, specs[name], folder)
            for name in STUDIES if study is None or name == study}
