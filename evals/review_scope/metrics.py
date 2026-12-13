"""Metrics over validated observations. Each question carries all paired outputs."""

from itertools import product
from math import fsum
from random import Random
from statistics import mean

from .data import POSITIVE, SHARED, STUDIES


def ratio(a, b):
    return a / b if b else None


def selection(row, method):
    return row.get("selected", row["rankings"])[method]


def recall(gold, selected):
    return len(gold.intersection(selected)) / len(gold)


def complete(row, method):
    return int(set(row["required"]).issubset(selection(row, method)))


def ranking(positives, method):
    """Report top-three metrics on positives only, separately from delivery."""
    hits = required = exact = full = 0
    recalls = []
    for row in positives:
        gold = set(row["required"])
        chosen = set(selection(row, method))
        full += gold <= chosen
        exact += gold == chosen
        hits += len(gold & chosen)
        required += len(gold)
        recalls.append(recall(gold, chosen))
    return dict(n=len(positives), complete=full, exact=exact, hits=hits,
                omitted=required - hits, recall_at_3=mean(recalls),
                micro_recall=hits / required, precision_at_3=hits / (3 * len(positives)))


def delivery(rows, policy):
    answered = delivered = exact = wrong = negatives = 0
    silent = trimmed = hits = sent = negative_slots = 0
    precisions, recalls = [], []
    for row in rows:
        output = set(row["emitted"][policy])
        if row["kind"] not in POSITIVE:
            negatives += 1
            wrong += bool(output)
            negative_slots += len(output)
            continue
        gold = set(row["required"])
        recovered = gold.issubset(row["rankings"]["B5"])
        silent += recovered and not output
        trimmed += recovered and bool(output) and not gold <= output
        delivered += gold <= output
        exact += gold == output
        recalls.append(recall(gold, output))
        if output:
            answered += 1
            hits += len(output & gold)
            sent += len(output)
            precisions.append(len(output & gold) / len(output))
    n = len(recalls)
    return dict(answered=answered, abstained=n - answered, response_rate=answered / n,
                delivered=delivered, exact=exact, incomplete=answered - delivered,
                recoverable_abstentions=silent, recoverable_trims=trimmed,
                negative_answers=wrong, negative_rate=ratio(wrong, negatives),
                negative_abstentions=negatives - wrong, negative_slots=negative_slots,
                extra_slots=sent - hits, positive_slots=sent, hits=hits,
                micro_precision=ratio(hits, sent), macro_precision=ratio(fsum(precisions), answered),
                macro_recall=mean(recalls))


def stages(positives, method):
    physical = retrieval = selection_loss = success = 0
    extra = irrelevant = slots = covered = parts = 0
    fractions, recalls = [], []
    for row in positives:
        gold = set(row["required"])
        pool = row["rankings"][SHARED.get(method, method)]
        chosen = set(selection(row, method))
        if not row["feasible"]:
            physical += 1
        elif not gold.issubset(pool):
            retrieval += 1
        elif not gold <= chosen:
            selection_loss += 1
        else:
            success += 1
        recalls.append(recall(gold, pool))
        slots += len(chosen)
        extra += len(chosen.intersection(row["extra"]))
        irrelevant += len(chosen - gold - set(row["extra"]))
        count = sum(set(part) <= chosen for part in row["parts"])
        covered += count
        parts += len(row["parts"])
        fractions.append(count / len(row["parts"]))
    return dict(physical=physical, retrieval_loss=retrieval, selection_loss=selection_loss,
                successes=success, candidate_ceiling=success + selection_loss,
                candidate_recall=mean(recalls), slots=slots, complementary=extra,
                irrelevant=irrelevant, covered=covered, responsibilities=parts,
                macro_coverage=mean(fractions))


def paired(rows, value, grouped=False):
    """Compute one difference per row before any aggregation."""
    deltas = [value(row) for row in rows]
    wins = sum(d > 0 for d in deltas)
    losses = sum(d < 0 for d in deltas)
    result = dict(n=len(rows), wins=wins, ties=len(rows) - wins - losses,
                  losses=losses, delta=mean(deltas))
    if not grouped:
        return result

    # Resample whole families, retaining query weighting inside each replicate.
    families = {}
    for row, delta in zip(rows, deltas):
        families.setdefault(row["family"], []).append(delta)
    totals = [(fsum(v), len(v)) for _, v in sorted(families.items())]
    size = len(totals)
    rng = Random(1729)
    samples = []
    for _ in range(5000):
        draw = [rng.choice(totals) for _ in range(size)]
        samples.append(fsum(u for u, _ in draw) / sum(n for _, n in draw))
    samples.sort()
    observed = abs(fsum(deltas))
    extreme = 0
    for signs in product((-1, 1), repeat=size):
        signed = fsum(sign * total for sign, (total, _) in zip(signs, totals))
        extreme += abs(signed) >= observed - 1e-12
    result.update(families=size, interval_95=[samples[125], samples[4874]],
                  p_two_sided=extreme / (2 ** size))
    return result


def evaluate(name, rows):
    split, methods, policies = STUDIES[name]
    positives = [row for row in rows if row["kind"] in POSITIVE]
    result = dict(split=split, observations=len(rows), positives=len(positives),
                  negatives=len(rows) - len(positives), families=len({r["family"] for r in rows}),
                  projects=len({r["project"] for r in rows}), rankings={}, policies={}, pairs={})
    groups = {k: [r for r in positives if len(r["required"]) == k] for k in (1, 2, 3)}
    for method in methods:
        scores = ranking(positives, method)
        if name == "coverage":
            scores.update(stages(positives, method))
        scores["by_required"] = {}
        for k, group in groups.items():
            if group:
                cut = dict(n=len(group), complete=sum(complete(r, method) for r in group))
                if name == "coverage":
                    cut.update(stages(group, method))
                scores["by_required"][str(k)] = cut
        result["rankings"][method] = scores
    for policy in policies:
        result["policies"][policy] = delivery(rows, policy)

    pairs = result["pairs"]
    if name == "retrieval":
        for left, right in (("B5", "B3-path"), ("pair", "B5")):
            pairs[f"{left}_vs_{right}"] = paired(
                positives, lambda r: complete(r, left) - complete(r, right))
    elif name == "selective":
        def delivered(row, p):
            return int(set(row["required"]).issubset(row["emitted"][p]))

        for policy in policies:
            if policy != "C0":
                pairs[f"{policy}_vs_C0"] = paired(
                    positives, lambda r: delivered(r, policy) - delivered(r, "C0"))
    else:
        pairs["primary"] = paired(
            groups[3], lambda r: complete(r, "greedy") - complete(r, "turns"), grouped=True)
        pairs["secondary_recall"] = paired(
            positives, lambda r: recall(set(r["required"]), selection(r, "greedy"))
            - recall(set(r["required"]), selection(r, "B5")), grouped=True)
        result["greedy_exact_same_set"] = sum(
            set(selection(r, "greedy")) == set(selection(r, "exact")) for r in positives)
    return result
