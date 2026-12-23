"""Intercambio de vistas del escritorio y la CLI sin importar Qt."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from code_review_orchestrator.desktop import session
from code_review_orchestrator.diff_review import review_diff as diff
from evals.compare_review_runs.fixtures import git_fixture
from process_environment import base_environment


ROOT = Path(__file__).resolve().parents[1]
APP = "cálculo final.py"
QUESTION = "¿Se mantiene el cálculo?"


class DesktopSessionTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        env = dict(base_environment(), HOME=str(self.home), TMPDIR=str(self.home),
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.enterContext(patch.dict(os.environ, env, clear=True))
        for name in ("invoke_reviewer", "resolved_pr", "run_review", "validate_codex_provider"):
            self.enterContext(patch.object(diff, name, side_effect=AssertionError))
        self.repo = self.home / "copia local ú"
        self.path = self.home / "vista CLI.json"
        self.marker = self.home / "ejecución"

    def project(self):
        storage = self.home / "objetos.git"
        code = f"from pathlib import Path\nPath({str(self.marker)!r}).touch()\n# \u202e\\u202e\t\r\n"
        self.ids = git_fixture(storage, [
            ({APP: "total = 1", "antes.cpp": ""}, None),
            ({APP: code, "alta.py": "", "README.md": "fuera"}, 1),
            ({APP: "POSTERIOR"}, 2),
            ({"rama.py": ""}, 1),
            ({"cambio.py": ""}, 3),
        ])
        subprocess.run(["git", "-C", storage, "worktree", "add", "-q", "--detach",
                        self.repo, self.ids[2]], check=True, timeout=10)

    def cli(self, *args):
        return subprocess.check_output(
            [sys.executable, "-B", "-m", "code_review_orchestrator", "review-diff",
             "--repo", self.repo, *args], cwd=ROOT, timeout=15)

    def test_roundtrip_is_byte_identical_and_keeps_the_inspected_commits(self):
        self.project()
        with patch.object(diff, "source_at", side_effect=AssertionError):
            inventory = session.inspect(self.repo)
        subprocess.run(["git", "-C", self.repo, "switch", "-q", "--detach", self.ids[3]],
                       check=True, timeout=10)
        paths = ["antes.cpp", APP, "alta.py"]
        view = session.prepare(inventory, paths, "  " + QUESTION + "  ")
        self.assertIsNone(inventory.data)
        self.assertFalse(list(self.home.glob("cro-vista-*")))
        saved = session.save(view)
        self.assertEqual(saved.parent.parent, self.home)
        self.cli("--base", self.ids[1], "--candidate", self.ids[2],
                 *(arg for path in paths for arg in ("--file", path)),
                 "--criterion", QUESTION, "--save-preview", self.path)
        self.assertEqual(self.path.read_bytes(), view.data)
        self.assertEqual(saved.read_bytes(), view.data)
        self.assertEqual(self.cli("--from-preview", saved, "--format", "text"), view.text.encode())
        subprocess.run(["git", "-C", self.repo, "switch", "-q", "--detach", self.ids[5]],
                       check=True, timeout=10)
        with (patch.object(session.guided, "last_change", side_effect=AssertionError),
              patch.object(diff, "explain_local_files", side_effect=AssertionError)):
            history = session.reopen(self.repo, self.path)
        self.assertEqual(history.origin, "history")
        self.assertIsNone(history.scope)
        self.assertEqual((history.base, history.candidate), (self.ids[1], self.ids[2]))
        self.assertEqual(history.text, view.text)
        self.assertEqual([entry["archivo"] for entry in history.materials["archivos"]], paths)
        self.assertNotIn("POSTERIOR", history.text)
        self.assertNotIn("cambio.py", history.text)
        self.assertIn(r"\u202e\\u202e\t\r", history.text)
        self.assertFalse(self.marker.exists())
        with self.assertRaises(ValueError):
            session.save(history)

    def test_history_requires_the_worktree_or_bare_root_before_reading_materials(self):
        self.project()
        view = session.prepare(session.inspect(self.repo), [APP], QUESTION)
        saved = session.save(view)
        # El bare de la prueba no tiene HEAD que se pueda resolver a un commit.
        for root in (self.repo, self.home / "objetos.git"):
            with self.subTest(root=root):
                child = root / "OTRO PROYECTO"
                child.mkdir()
                with patch.object(diff, "validate_preview_bytes", side_effect=AssertionError):
                    with self.assertRaisesRegex(ValueError, "raíz"):
                        session.reopen(child, saved)
                history = session.reopen(root, saved)
                self.assertEqual(history.repo, root)
                self.assertEqual(history.materials, view.materials)

    def test_all_criteria_and_historical_origins_are_reconstructed_offline(self):
        self.project()
        criteria = [QUESTION, "Siguiente\ncriterio\tcon barra \\t"]
        self.cli("--base", self.ids[4], "--candidate", self.ids[2], "--merge-base",
                 "--file", APP, "--criterion", criteria[0], "--criterion", criteria[1],
                 "--model", "ejemplo", "--save-preview", self.path)
        local = session.reopen(self.repo, self.path)
        self.assertIn("ancestro común", local.provenance)
        self.assertIn(self.ids[4], local.text)
        self.assertEqual(local.base, self.ids[1])
        doc = json.loads(self.path.read_bytes())
        doc.pop("diff_local")
        url = "https://github.com/example/demo/pull/42"
        doc["pull_request"] = dict(url=url, base_rama=self.ids[4],
                                   candidato=self.ids[2], ancestro_comun=self.ids[1])
        doc["comando_vista_previa"] = ["touch", str(self.marker)]
        self.path.write_bytes(diff.json_bytes(doc))
        with patch.object(os, "open", wraps=os.open) as opened:
            pr = session.reopen(self.repo, self.path)
        self.assertEqual(sum(call.args[0] == self.path for call in opened.call_args_list), 1)
        self.assertIn("PR", pr.provenance)
        self.assertEqual(pr.materials, local.materials)
        self.assertEqual(pr.materials["criterios"], criteria)
        self.assertIn(url, pr.text)
        self.assertIn("Modelo: ejemplo", pr.text)
        self.assertNotIn("comando_vista_previa", pr.text)
        self.assertFalse(self.marker.exists())

    def test_rejects_bad_views_without_disclosing_their_contents(self):
        self.project()
        view = session.prepare(session.inspect(self.repo), [APP], QUESTION)
        self.path.write_bytes(view.data)
        other = self.home / "otro.git"
        git_fixture(other, [({}, None)])
        with self.assertRaisesRegex(ValueError, "commits"):
            session.reopen(other, self.path)
        doc = json.loads(view.data)
        doc["materiales"]["archivos"][0]["diff"] = "SECRETO"
        for raw in (diff.json_bytes(doc), b'{"SECRETO":1,"SECRETO":2}'):
            self.path.write_bytes(raw)
            with self.assertRaises(ValueError) as error:
                session.reopen(self.repo, self.path)
            self.assertNotIn("SECRETO", session.error_message(error.exception))
        pipe = self.home / "pipe"
        os.mkfifo(pipe)
        link = self.home / "enlace.json"
        link.symlink_to(self.path)
        for special in (pipe, link):
            with self.assertRaisesRegex(ValueError, "sin enlaces"):
                session.reopen(self.repo, special)
        self.assertFalse(list(self.home.glob("cro-vista-*")))

    def test_only_eligible_entries_and_visible_criteria_can_be_prepared(self):
        self.project()
        inventory = session.inspect(self.repo)
        for text in ("", " ", "x" * 501, "a\t", "a\u202e", "x\n"):
            self.assertFalse(session.criterion_valid(text))
            with self.assertRaises(ValueError):
                session.prepare(inventory, [APP], text)
        self.assertTrue(session.criterion_valid("s"))
        self.assertTrue(session.criterion_valid(" " + "ú" * 500 + " "))
        with patch.object(diff, "source_at", side_effect=AssertionError):
            for paths in (["README.md"], ["rama.py"], [APP, APP], []):
                with self.assertRaises(ValueError):
                    session.prepare(inventory, paths, QUESTION)
        with self.assertRaises(ValueError):
            session.save(inventory)

    def test_demo_cannot_be_saved_or_reprepared(self):
        view = session.demo()
        self.assertEqual(view.origin, "demo")
        self.assertIsNone(view.repo)
        self.assertIsNone(view.data)
        self.assertIn("+subtotal = 0", view.text)
        with self.assertRaises(ValueError):
            session.save(view)
        with self.assertRaises(ValueError):
            session.prepare(view, ["src/informe final.py"], QUESTION)
        self.assertEqual(list(self.home.iterdir()), [])
