from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
ENTRY_POINTS = {
    "find_review_runs": ("inventory", ("search",)),
    "select_review_runs": ("selection", ("choose",)),
    "compare_review_runs": ("comparison", ("compare", "read_review", "LocalGit")),
    "compare_review_history": ("history", ("history",)),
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


class SavedReviewEntryPoints(unittest.TestCase):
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
        for legacy, (name, symbols) in ENTRY_POINTS.items():
            for order in ("legacy", "package"):
                with self.subTest(script=legacy, first=order):
                    result = self.python("-c", CHECK_IMPORT_ORDER, legacy,
                                         f"saved_reviews.{name}", order, "main", *symbols)
                    self.assertEqual(result.returncode, 0, result.stderr)
