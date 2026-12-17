"""Show how changing adjacency can remove a unittest module error."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SHARED = """\
import unittest

events = []
visits = 0

def setUpModule():
    global visits
    visits += 1
    events.append(f"enter {visits}")

def tearDownModule():
    events.append(f"leave {visits}")
    if visits == 2:
        raise RuntimeError("second teardown")

class Left(unittest.TestCase):
    def test_left(self):
        events.append("left")

class Right(unittest.TestCase):
    def test_right(self):
        events.append("right")
"""

BRIDGE = """\
import unittest
from study_fixture import events

class Bridge(unittest.TestCase):
    def test_middle(self):
        events.append("middle")
"""


class Record(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.passed = []
        self.exceptions = []

    def addSuccess(self, test):
        self.passed.append(test.id())
        super().addSuccess(test)

    def addError(self, test, err):
        self.exceptions.append((test.id(), err[0], err[1].args))
        super().addError(test, err)


def expected_trace(mode):
    if mode == "reference":
        return ["enter 1", "left", "leave 1", "middle", "enter 2", "right", "leave 2"]
    return ["enter 1", "left", "right", "leave 1", "middle"]


def demonstrate(mode, folder):
    (folder / "study_fixture.py").write_text(SHARED, encoding="utf-8")
    (folder / "test_a.py").write_text("from study_fixture import Left\n", encoding="utf-8")
    (folder / "test_bridge.py").write_text(BRIDGE, encoding="utf-8")
    (folder / "test_z.py").write_text("from study_fixture import Right\n", encoding="utf-8")
    suite = unittest.TestLoader().discover(str(folder))
    left = "study_fixture.Left.test_left"
    right = "study_fixture.Right.test_right"
    middle = "test_bridge.Bridge.test_middle"
    if mode == "reference":
        ids = [left, middle, right]
        errors = [("tearDownModule (study_fixture)", RuntimeError, ("second teardown",))]
    else:
        first, bridge, last = suite
        suite = unittest.TestSuite([first, last, bridge])
        ids = [left, right, middle]
        errors = []

    result = Record()
    suite.run(result)
    events = sys.modules["study_fixture"].events
    print(mode, "->", ", ".join(events))
    if (events != expected_trace(mode) or result.testsRun != 3 or result.passed != ids
            or result.exceptions != errors or len(result.errors) != len(errors)
            or result.failures or result.skipped or result.expectedFailures
            or result.unexpectedSuccesses or result.wasSuccessful() != (not errors)):
        raise RuntimeError(f"Unexpected result: {result!r} {result.errors} {result.failures}")
    for fixture, kind, args in result.exceptions:
        print(f"{fixture}: {kind.__name__}: {args[0]}")
    return int(not result.wasSuccessful())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("reference", "grouped", "check"))
    mode = parser.parse_args().mode
    if mode == "check":
        for variant, expected in (("reference", 1), ("grouped", 0)):
            command = [sys.executable, "-I", "-B", __file__, variant]
            child = subprocess.run(command, capture_output=True, text=True, timeout=15)
            print(child.stdout, end="")
            transcript = [variant + " -> " + ", ".join(expected_trace(variant))]
            if variant == "reference":
                transcript.append("tearDownModule (study_fixture): RuntimeError: second teardown")
            if (child.returncode != expected or child.stderr
                    or child.stdout.splitlines() != transcript + ["verified"]):
                raise RuntimeError(f"{variant} exited {child.returncode}: {child.stderr}")
        return 0
    with tempfile.TemporaryDirectory() as name:
        code = demonstrate(mode, Path(name))
    print("verified")
    return code


if __name__ == "__main__":
    sys.exit(main())
