"""Dispatch to the existing workflow parsers."""

import argparse
from importlib import import_module
import sys


PROG = "python3 -m code_review_orchestrator"
COMMANDS = {
    "inventory": (".saved_reviews.inventory", "Find saved reviews or list a collection."),
    "select": (".saved_reviews.selection", "Save an ordered pair of reviews."),
    "compare": (".saved_reviews.comparison", "Compare two reviews or reopen a saved pair."),
    "history": (".saved_reviews.history", "Track findings across successive reviews."),
    "plan": (".planning.plan_project", "Draft or continue a project plan."),
    "prepare": (".planning.prepare_project", "Export a draft task from a saved plan."),
    "plan-pr-review": (".planning.plan_pr_review", "Plan or inspect the scope of a diff review."),
    "review-diff": (".diff_review.review_diff", "List changed files or review a selected diff."),
    "inspect-run": (".inspection.run", "Inspect a saved orchestration run."),
    "inspect-project": (".inspection.project", "Read a project orchestration summary."),
    "export-runs": (".exporting.csv_runs", "Export inspector JSON documents to CSV."),
}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    descriptions = "\n".join(f"  {name:<16} {description}"
                             for name, (_, description) in COMMANDS.items())
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Review diffs, inspect runs and work with project plans from the checkout.",
        usage="%(prog)s COMMAND [ARGS]",
        epilog=f"Commands:\n{descriptions}\n\nRun %(prog)s COMMAND --help for its arguments.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument("command", metavar="COMMAND", choices=COMMANDS)
    if not argv:
        parser.print_help()
        return 0
    command = parser.parse_args(argv[:1]).command
    module, _ = COMMANDS[command]
    return import_module(module, __package__).main(argv[1:], prog=f"{PROG} {command}")


if __name__ == "__main__":
    raise SystemExit(main())
