"""Replay metrics for frozen synthetic review scopes offline."""

import argparse
import json
import sys

from .data import DataError, IntegrityError, STUDIES, load
from .metrics import evaluate


LIMIT = "Frozen synthetic predictions only. Human evaluation and real-world validity remain open."


def render(report):
    lines = []
    for name, result in report["studies"].items():
        if report["verified_only"]:
            lines.append(f"{name} | Verified observations {result['observations']}")
            continue
        n, neg = result["positives"], result["negatives"]
        lines.append(f"{name.upper()} | Positives {n} | Negatives {neg} | Families {result['families']}")
        lines.append("Ranking         Complete   Recall@3   Precision@3")
        for method, scores in result["rankings"].items():
            full = f"{scores['complete']}/{n}"
            lines.append(f"{method:14} {full:>9} {scores['recall_at_3']:>10.2%}"
                         f" {scores['precision_at_3']:>13.2%}")
        if result["policies"]:
            lines.append("Policy       Answered (+)    Complete (+)    Answered (-)")
        for policy, scores in result["policies"].items():
            answered = f"{scores['answered']}/{n}"
            delivered = f"{scores['delivered']}/{n}"
            wrong = f"{scores['negative_answers']}/{neg}"
            lines.append(f"{policy:12} {answered:>12} {delivered:>15} {wrong:>15}")
        if name == "coverage":
            greedy = result["rankings"]["greedy"]
            cuts = greedy["by_required"]
            lines.append("Greedy complete by required files: " + ", ".join(
                f"{k} -> {v['complete']}/{v['n']}" for k, v in cuts.items()))
            lines.append(f"Positive slots: {greedy['hits']} required, {greedy['complementary']} "
                         f"complementary, {greedy['irrelevant']} irrelevant")
            three = cuts["3"]
            baseline = result["rankings"]["turns"]["by_required"]["3"]
            pair = result["pairs"]["primary"]
            lines.append(f"Primary (3 required): greedy {three['complete']}/{three['n']}, "
                         f"turns {baseline['complete']}/{baseline['n']}")
            lines.append(f"Losses: physical {three['physical']}, retrieval {three['retrieval_loss']}, "
                         f"selection {three['selection_loss']}. Ceiling {three['candidate_ceiling']}/{three['n']}")
            lines.append(f"Paired | Wins {pair['wins']} | Ties {pair['ties']} | Losses {pair['losses']}")
            low, high = pair["interval_95"]
            lines.append(f"Delta {pair['delta']*100:+.2f} pp, family 95% interval "
                         f"[{low*100:+.2f}, {high*100:+.2f}] pp, p={pair['p_two_sided']:.4g}")
            lines.append("Primary +10 pp target: " + ("met" if pair["delta"] >= .10 else "missed"))
            delta = result["pairs"]["secondary_recall"]["delta"]
            lines.append(f"Secondary Recall@3, greedy vs B5: {100*delta:+.2f} pp")
        lines.append("")
    return "\n".join(lines + [LIMIT])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--study", choices=STUDIES, help="evaluate one holdout (default: all)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--verify", action="store_true", help="check hashes and data without scoring")
    args = parser.parse_args(argv)
    try:
        batches = load(args.study)
        report = dict(version=1, verified_only=args.verify, limitation=LIMIT, studies={})
        for name, rows in batches.items():
            report["studies"][name] = (dict(observations=len(rows)) if args.verify
                                       else evaluate(name, rows))
        print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False)
              if args.format == "json" else render(report))
        return 0
    except (DataError, IntegrityError, OSError) as exc:
        print(f"review_scope: {exc}", file=sys.stderr)
        if isinstance(exc, IntegrityError):
            return 4
        return 3 if isinstance(exc, DataError) else 1


if __name__ == "__main__":
    sys.exit(main())
