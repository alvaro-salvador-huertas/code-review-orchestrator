#!/usr/bin/env python3
"""Generate two saved reviews with a local double and compare them."""

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from evals.compare_review_runs.fixtures import git_fixture, response_for
import review_diff


REPORT = "report final.py"
BODY = "def total():\n    subtotal = 0\n    return subtotal\n"
CRITERIA = ["Check how the report computes its total."]


def simulated_review(repo, directory, base, candidate, files, observations):
    materials = review_diff.prepare(repo, base, candidate, files, CRITERIA)

    def simulated_reviewer(workspace, response, prompt, log, *, on_invoke, **settings):
        on_invoke()
        response.write_bytes(review_diff.json_bytes(response_for(materials, observations)))
        return {"estado": "finalizada", "codigo_salida": 0, "invocaciones": 1,
                "procedencia": "doble_local", "comando": ["simulated-reviewer"]}

    with patch.object(review_diff, "invoke_reviewer", side_effect=simulated_reviewer):
        result = review_diff.run_review(materials, directory)
    if result["estado"] != "informe_disponible":
        raise ValueError(f"El doble no generó un informe: {result.get('detalle', result['estado'])}")


def compare(repo, earlier, later, output_format):
    command = [sys.executable, "-B", str(PROJECT / "compare_review_runs.py"), "--repo", str(repo),
               "--anterior", str(earlier), "--posterior", str(later), "--format", output_format]
    return subprocess.run(command, check=False).returncode


def demo(root, output_format):
    root.mkdir()
    repo = root / "repo.git"
    commits = git_fixture(repo, [({}, None), ({REPORT: BODY}, 1), ({REPORT: "# Daily report\n" + BODY}, 2)])
    impact = "Review the initialization of subtotal."
    old, new = root / "first", root / "second"
    simulated_review(repo, old, commits[1], commits[2], [REPORT], [(REPORT, 2, impact)])
    simulated_review(repo, new, commits[1], commits[3], [REPORT], [(REPORT, 3, impact)])
    if output_format == "text":
        print("Demo sintética. Se usó un revisor simulado local.", flush=True)
    return compare(repo, old, new, output_format)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Keep the fixture and reports in a new directory")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    if args.output is not None:
        return demo(args.output, args.format)
    with tempfile.TemporaryDirectory(prefix="cro-compare-demo-") as directory:
        return demo(Path(directory) / "fixture", args.format)


if __name__ == "__main__":
    raise SystemExit(main())
