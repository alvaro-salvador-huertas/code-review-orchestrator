"""Entrada desde las fuentes con repositorios locales y sin proveedores."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from code_review_orchestrator.diff_review import guided, review_diff as diff
from process_environment import base_environment


ROOT = Path(__file__).resolve().parents[1]
CRO = ROOT / "cro"
CRITERION = "¿Se mantiene el cálculo del índice?"


class GuidedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "mi proyecto ú"
        self.repo.mkdir()
        self.env = dict(base_environment(), HOME=str(self.root), TMPDIR=str(self.root),
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.git("init", "-q", "-b", "inicio")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.enterContext(patch.object(diff, "invoke_reviewer", side_effect=AssertionError))
        self.enterContext(patch.object(diff, "resolved_pr", side_effect=AssertionError))

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.repo, *args], env=self.env,
                                       text=True, timeout=10).strip()

    def commit(self, **files):
        for name, body in files.items():
            (self.repo / name).write_bytes(body if isinstance(body, bytes) else body.encode())
        self.git("add", ".")
        self.git("commit", "-qm", "Fixture", "--allow-empty")
        return self.git("rev-parse", "HEAD")

    def cli(self, *args, status=0, python=False):
        command = [sys.executable, CRO] if python else [CRO]
        result = subprocess.run([*command, *args], cwd=self.root, env=self.env, input="1\nleer\ng\n",
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr if status else result.stdout

    def interact(self, *entries, status=0):
        out, err = io.StringIO(), io.StringIO()
        out.isatty = lambda: True
        with (patch.dict(os.environ, self.env), redirect_stdout(out), redirect_stderr(err),
              patch("sys.stdin.isatty", return_value=True),
              patch("builtins.input", side_effect=entries)):
            code = guided.main(["preview", str(self.repo)])
        self.assertEqual(code, status, err.getvalue())
        return out.getvalue() + err.getvalue()

    def test_help_and_untrusted_arguments_cannot_select_other_actions(self):
        for args in ([], ["--help"]):
            help_text = self.cli(*args)
            for fragment in ("./cro demo", "./cro preview", "code_review_orchestrator --help"):
                self.assertIn(fragment, help_text)
        for args in (["demo", "--invoke-model"], ["preview", ".", "--invoke-planner"],
                     ["preview", ".", "--otra\033[31m"], ["review-diff"]):
            self.assertNotIn("\033", self.cli(*args, status=2))
        self.assertEqual(list(self.root.iterdir()), [self.repo])

    def test_demo_matches_original_fixture_is_short_and_does_not_persist(self):
        brief = self.cli("demo")
        self.assertEqual(brief, self.cli("demo", python=True))
        self.assertLessEqual(len(brief.splitlines()), 18)
        self.assertLessEqual(max(map(len, brief.splitlines())), 80)
        for text in ("sintético", "Elegibles por metadatos: 1", "Excluidos: 0",
                     "-subtotal = 1", "+subtotal = 0", "versiones completas", "sin envío"):
            self.assertIn(text, brief)
        detail = self.cli("demo", "--full")
        self.assertIn("38e7e6046d89335c2f1cc3b12770725b6ef1c21e", detail)
        self.assertIn("Versiones completas", detail)
        self.assertEqual(list(self.root.iterdir()), [self.repo])
        with patch.object(diff, "validate_preview_bytes", side_effect=ValueError("rechazo")), \
                redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            self.assertEqual(guided.main(["demo"]), 2)
            self.assertEqual(out.getvalue(), "")

    def test_non_interactive_never_reads_selected_sources(self):
        self.commit()
        self.commit(**{"a.py": "PRIVADO", "doc.md": "x", "big.py": "a" * (diff.MAX_FILE + 1)})
        self.env.update(GIT_DIR="/inexistente", GIT_WORK_TREE="/", GIT_INDEX_FILE="/no")
        output = self.cli("preview", self.repo.name)
        self.assertIn("Elegibles por metadatos: 1 · Excluidos: 2", output)
        self.assertIn("24 KiB", output)
        self.assertIn("extensión", output)
        self.assertNotIn("PRIVADO", output)
        for stdin, stdout in ((False, True), (True, False)):
            with (redirect_stdout(io.StringIO()) as stream, patch("sys.stdin.isatty", return_value=stdin),
                  patch.object(stream, "isatty", return_value=stdout),
                  patch.object(diff, "source_at", side_effect=AssertionError),
                  patch("builtins.input", side_effect=AssertionError)):
                self.assertEqual(guided.main(["preview", str(self.repo)]), 0)
                self.assertIn("sin redirigir", stream.getvalue())

    def test_refuse_outer_project_missing_head_root_commit_and_shallow_boundary(self):
        self.assertIn("HEAD", self.cli("preview", self.repo, status=2))
        self.commit()
        self.assertIn("padre", self.cli("preview", self.repo, status=2))
        self.commit(**{"a.py": "x"})
        child = self.repo / "hija"
        child.mkdir()
        self.assertIn("raíz", self.cli("preview", child, status=2))
        self.cli("preview", child / "missing", status=2)
        self.git("clone", "-q", "--depth=1", self.repo.as_uri(), self.root / "corta")
        self.assertIn("historial", self.cli("preview", "corta", status=2))

    def test_merge_uses_first_parent_even_in_linked_worktree(self):
        self.commit()
        self.git("switch", "-qc", "otra")
        self.commit(**{"a.py": "x"})
        self.git("switch", "-q", "inicio")
        first = self.commit(**{"b.py": "y"})
        self.git("merge", "-q", "--no-ff", "-m", "Unir", "otra")
        self.git("worktree", "add", "-q", "--detach", self.root / "enlace")
        output = self.cli("preview", "enlace")
        self.assertIn(first[:10], output)
        self.assertIn("a.py", output)
        self.assertNotIn("b.py", output)

    def test_empty_change_and_documentation_are_distinct(self):
        self.commit()
        self.commit()
        self.assertIn("No hay diferencias", self.interact())
        self.commit(**{"a.md": ""})
        self.assertIn("Ningún archivo", self.interact())

    def test_selection_retries_and_pinned_commit_match_advanced_preview(self):
        base = self.commit()
        head = self.commit(**{f"{n}.py": str(n) for n in range(10)})
        self.assertIn("Faltan 4", self.cli("preview", self.repo))
        self.assertIn("10. 9.py", self.cli("preview", self.repo, "--all"))
        original = guided.choose

        def moved(scope):
            self.commit(**{"9.py": "posterior"})
            return original(scope)

        with patch.object(guided, "choose", moved):
            text = self.interact("", "1 1", "1 2 3 4", "0", "99", "v", "10 1",
                                 "  ", "x" * 501, "a\033b", CRITERION, "d", "g")
        self.assertEqual(text.count("números distintos"), 5)
        self.assertEqual(text.count("caracteres visibles"), 3)
        self.assertIn("Elegibles sin seleccionar: 8", text)
        self.assertIn("Contexto parcial", text)
        self.assertNotIn("posterior", text)
        path, = self.root.glob("cro-vista-*/vista.json")
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        expected = self.root / "control.json"
        cli = [sys.executable, "-B", "-m", "code_review_orchestrator", "review-diff", "--repo", self.repo]
        subprocess.run([*cli, "--base", base, "--candidate", head, "--file", "9.py", "--file", "0.py",
                        "--criterion", CRITERION, "--save-preview", expected], check=True, env=self.env, cwd=ROOT)
        self.assertEqual(expected.read_bytes(), path.read_bytes())
        reopen = shlex.split(text.splitlines()[-1])
        detail = subprocess.check_output(reopen, cwd=ROOT, env=self.env, text=True)
        self.assertIn(detail, text)
        data = json.loads(path.read_bytes())
        data["materiales"]["archivos"][0]["diff"] = "ALTERADO"
        path.write_bytes(diff.json_bytes(data))
        result = subprocess.run(reopen, cwd=ROOT, env=self.env, capture_output=True)
        self.assertEqual((result.returncode, result.stdout), (2, b""))

    def test_controls_cannot_forge_headers_and_dirty_files_stay_out(self):
        self.commit()
        self.commit(**{"ú.py": "x\r\x1b[2J\nVista validada\n" + "a" * 100,
                       "a\nFALSO.py": "", "mal\udcff.py": ""})
        (self.repo / "ú.py").write_text("NO MOSTRAR")
        before = self.git("status", "--porcelain")
        text = self.interact("", CRITERION, "d", "s")
        self.assertIn("ú.py", text)
        self.assertIn("[recorte]", text)
        self.assertIn("hex: " + b"mal\xff.py".hex(), text)
        self.assertIn("a\\nFALSO.py", text)
        for value in ("\r", "\x1b", "\nVista validada\n", "NO MOSTRAR"):
            self.assertNotIn(value, text)
        self.assertEqual(before, self.git("status", "--porcelain"))
        self.assertEqual(list(self.root.iterdir()), [self.repo])

    def test_long_replacement_shows_both_sides_without_unbounded_output(self):
        self.commit(**{"a.py": "antes\n" * 20})
        self.commit(**{"a.py": "después\n" * 20})
        text = self.interact("", CRITERION, "s")
        self.assertIn("| -antes", text)
        self.assertIn("| +después", text)
        self.assertEqual(text.count("  | "), 6)
        self.assertIn("34 líneas", text)

    def test_content_and_combined_budget_are_checked_after_selection(self):
        self.commit()
        self.commit(**{"a.py": b"\0", "b.py": b"\xff"})
        for choice in ("1", "2"):
            self.assertNotIn("Vista validada", self.interact(choice, CRITERION, status=2))
        self.commit(**{f"{n}.py": "x" * 22000 for n in range(3)})
        self.commit(**{f"{n}.py": "y" * 22000 for n in range(3)})
        self.assertIn("combinado", self.interact("1 2 3", CRITERION, status=2))

    def test_cancellation_eof_and_interrupt_never_save(self):
        self.commit()
        self.commit(**{"a.py": ""})
        for responses, status in ((["s"], 0), (["", "s"], 0), (["", EOFError()], 1),
                                  (["", CRITERION, KeyboardInterrupt()], 130)):
            self.interact(*responses, status=status)
        self.assertEqual(list(self.root.iterdir()), [self.repo])

    def test_save_cannot_follow_existing_link_or_write_under_the_project(self):
        destination = self.root / "existente"
        destination.write_text("privado")
        folder = self.root / "destino"
        folder.mkdir()
        (folder / "vista.json").symlink_to(destination)
        with patch.object(tempfile, "mkdtemp", return_value=str(folder)):
            with self.assertRaisesRegex(ValueError, "ya existe"):
                guided.save(self.repo, b"otro")
        self.assertEqual(destination.read_text(), "privado")
        with patch.object(Path, "home", return_value=self.repo):
            with self.assertRaises(ValueError):
                guided.save(self.repo, b"otro")
        self.assertEqual(list(folder.iterdir()), [folder / "vista.json"])
