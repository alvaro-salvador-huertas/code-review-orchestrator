from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
COMMANDS = {
    "inventory": "saved_reviews.inventory",
    "select": "saved_reviews.selection",
    "compare": "saved_reviews.comparison",
    "history": "saved_reviews.history",
    "plan": "planning.plan_project",
    "prepare": "planning.prepare_project",
    "plan-pr-review": "planning.plan_pr_review",
    "review-diff": "diff_review.review_diff",
    "inspect-run": "inspection.run",
    "inspect-project": "inspection.project",
    "export-runs": "exporting.csv_runs",
}


class CommandEntryPoints(unittest.TestCase):
    def python(self, *args):
        return subprocess.run([sys.executable, "-B", "-W", "default", *args], cwd=ROOT,
                              capture_output=True, text=True, timeout=15)

    def test_package_help_lists_commands_and_dispatches_subcommand_help(self):
        prefix = ("-m", "code_review_orchestrator")
        overview = self.python(*prefix, "--help")
        self.assertEqual(overview.returncode, 0, overview.stderr)
        self.assertIn("COMMAND --help", overview.stdout)
        for command, module in COMMANDS.items():
            with self.subTest(command=command):
                self.assertIn(command, overview.stdout)
                help_text = self.python(*prefix, command, "--help")
                self.assertEqual(help_text.returncode, 0, help_text.stderr)
                self.assertIn(f"python3 -m code_review_orchestrator {command}", help_text.stdout)
                parser_help = self.python("-c", f"from code_review_orchestrator.{module} import main; "
                                          f"main(['--help'], prog='python3 -m code_review_orchestrator {command}')")
                self.assertEqual(parser_help.returncode, 0, parser_help.stderr)
                self.assertEqual(help_text.stdout, parser_help.stdout)
                self.assertEqual((help_text.stderr, parser_help.stderr), ("", ""))
