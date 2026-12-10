from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
ENTRY_POINTS = {
    "find_review_runs": ("inventory", "saved_reviews.inventory", ("search",)),
    "select_review_runs": ("select", "saved_reviews.selection", ("choose",)),
    "compare_review_runs": ("compare", "saved_reviews.comparison", ("compare", "read_review", "LocalGit")),
    "compare_review_history": ("history", "saved_reviews.history", ("history",)),
    "plan_project": ("plan", "planning.plan_project", ("run_plan", "request_text")),
    "prepare_project": ("prepare", "planning.prepare_project", ("export_preparation",)),
    "plan_pr_review": ("plan-pr-review", "planning.plan_pr_review", ("inspect_proposal", "propose")),
    "review_diff": ("review-diff", "diff_review.review_diff", ("prepare", "from_preview")),
    "inspect_run": ("inspect-run", "inspection.run", ("read_inspection",)),
    "inspect_project": ("inspect-project", "inspection.project", ("read_inspection",)),
    "export_runs": ("export-runs", "exporting.csv_runs", ("COLUMNS", "parse_arguments")),
}

RUN_AFTER_IMPORT = """
import importlib
import runpy
import sys

name = sys.argv.pop(1)
importlib.import_module(name)
runpy.run_module(name, run_name="__main__", alter_sys=True)
"""

LOAD_FROM_PATH = """
import importlib.util
import sys

path = sys.argv.pop(1)
spec = importlib.util.spec_from_file_location("embedded_command", path)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)
assert sys.modules[spec.name] is module
assert callable(module.main)
sys.argv[0] = path
module.main(sys.argv[1:])
"""

CHECK_IMPORT_ORDER = """
import importlib
import sys

legacy, implementation, order, *symbols = sys.argv[1:]
names = (legacy, implementation) if order == "legacy" else (implementation, legacy)
for name in names:
    importlib.import_module(name)

historical = sys.modules[legacy]
canonical = sys.modules[implementation]
assert historical.__spec__.name == legacy
assert historical.__loader__ is historical.__spec__.loader
namespace = {}
exec(f"from {legacy} import *", namespace)
for symbol in symbols:
    assert getattr(historical, symbol) is getattr(canonical, symbol), symbol
    assert namespace[symbol] is getattr(canonical, symbol), symbol
"""


class CommandEntryPoints(unittest.TestCase):
    def python(self, *args):
        return subprocess.run([sys.executable, "-B", "-W", "default", *args], cwd=ROOT,
                              capture_output=True, text=True, timeout=15)

    def assert_same_help(self, expected, actual):
        self.assertEqual(expected.returncode, 0, expected.stderr)
        self.assertTrue(expected.stdout)
        self.assertEqual(actual.returncode, expected.returncode, actual.stderr)
        self.assertEqual(actual.stdout, expected.stdout)
        self.assertEqual(actual.stderr, expected.stderr)

    def test_run_module_after_import_keeps_the_cli_help(self):
        for name in ENTRY_POINTS:
            with self.subTest(script=name):
                self.assert_same_help(self.python("-m", name, "--help"),
                                      self.python("-c", RUN_AFTER_IMPORT, name, "--help"))

    def test_module_loaded_by_path_exposes_main_on_the_loaded_object(self):
        for name in ENTRY_POINTS:
            with self.subTest(script=name):
                path = ROOT / f"{name}.py"
                self.assert_same_help(self.python(path, "--help"),
                                      self.python("-c", LOAD_FROM_PATH, path, "--help"))

    def test_historical_exports_share_the_implementation_in_both_import_orders(self):
        for legacy, (_, module, symbols) in ENTRY_POINTS.items():
            for order in ("legacy", "package"):
                with self.subTest(script=legacy, first=order):
                    result = self.python("-c", CHECK_IMPORT_ORDER, legacy,
                                         f"code_review_orchestrator.{module}", order, "main", *symbols)
                    self.assertEqual(result.returncode, 0, result.stderr)

    def test_package_help_lists_commands_and_dispatches_subcommand_help(self):
        prefix = ("-m", "code_review_orchestrator")
        overview = self.python(*prefix, "--help")
        self.assertEqual(overview.returncode, 0, overview.stderr)
        self.assertIn("COMMAND --help", overview.stdout)
        for name, (command, _, _) in ENTRY_POINTS.items():
            with self.subTest(command=command):
                help_text = self.python(*prefix, command, "--help")
                self.assertEqual(help_text.returncode, 0, help_text.stderr)
                self.assertIn(f"python3 -m code_review_orchestrator {command}", help_text.stdout)
                expected = self.python(f"{name}.py", "--help")
                self.assertEqual(expected.returncode, 0, expected.stderr)
                historical = " ".join(expected.stdout.split())
                invocation = " ".join(help_text.stdout.split())
                self.assertIn(f"{name}.py", historical)
                legacy_prog = "python3 -B export_runs.py" if command == "export-runs" else f"{name}.py"
                if command == "review-diff":
                    historical = historical.replace("plan_pr_review.py --help",
                        "python3 -m code_review_orchestrator plan-pr-review --help")
                self.assertEqual(historical.replace(legacy_prog, f"python3 -m code_review_orchestrator {command}"),
                                 invocation)
