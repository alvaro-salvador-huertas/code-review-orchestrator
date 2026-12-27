"""Observación de un árbol sintético sin heredar herramientas ni cuentas."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from code_review_orchestrator.desktop import git_state, session
from process_environment import base_environment


class GitStateTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.repo = self.home / "árbol local"
        self.repo.mkdir()
        self.git("init", "-qb", "inicio")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("commit", "-qm", "base", "--allow-empty")
        self.file = self.repo / "a.py"
        self.file.write_text("valor = 1")
        (self.repo / ".gitignore").write_text("*.tmp\n")
        self.git("add", ".")
        self.git("commit", "-qm", "candidato")
        self.source = session.inspect(self.repo)

    def git(self, *args):
        env = dict(base_environment(), HOME=str(self.home), GIT_CONFIG_NOSYSTEM="1")
        return subprocess.check_output(["git", "-C", self.repo, *args], env=env, timeout=10).strip()

    def check(self):
        return git_state.check(self.source)

    def test_index_worktree_ignored_new_and_restore(self):
        clean = self.check()
        self.assertEqual(clean, git_state.State(self.source.candidate, b"refs/heads/inicio", True))
        (self.repo / "ignored.tmp").touch()
        (self.repo / ".git/info/exclude").write_text("excluded\n")
        (self.repo / "excluded").touch()
        self.assertEqual(clean, self.check())
        self.file.write_text("otro")
        self.assertTrue(self.check().modified)
        self.git("add", "a.py")
        self.assertTrue(self.check().staged)
        self.file.write_text("borrador")
        new = self.repo / "a\n b"
        new.touch()
        state = self.check()
        self.assertTrue(state.staged and state.modified and state.untracked)
        new.unlink()
        self.git("restore", "--source=HEAD", "--staged", "--worktree", ".")
        self.assertEqual(clean, self.check())

    def test_branch_detached_and_different_head_can_coexist_with_changes(self):
        self.git("switch", "-qc", "otra")
        branch = self.check()
        self.assertEqual(branch.head, self.source.candidate)
        self.assertEqual(branch.branch, b"refs/heads/otra")
        self.assertIn("Cambio de rama", branch.describe(branch.head, self.source.branch)[0])
        self.git("switch", "-q", "--detach", self.source.base)
        self.file.touch()
        state = self.check()
        self.assertEqual(state.head, self.source.base)
        self.assertFalse(state.branch)
        self.assertTrue(state.untracked)
        self.assertIn("HEAD distinto", state.describe(self.source.candidate)[0])

    def test_file_mode_matches_git_without_touching_index_refs_or_files(self):
        self.git("config", "--unset-all", "core.fileMode")
        self.file.chmod(0o755)
        index = self.repo / ".git/index"

        def snapshot():
            return (index.read_bytes(), index.stat().st_mtime_ns, self.git("show-ref", "--head"),
                    self.file.read_bytes(), self.file.stat().st_mode, self.file.stat().st_mtime_ns,
                    (self.repo / ".git/config").read_bytes())

        for setting, modified in ((None, True), ("true", True), ("false", False)):
            with self.subTest(setting=setting):
                if setting:
                    self.git("config", "core.fileMode", setting)
                expected = self.git("--no-optional-locks", "status", "--porcelain")
                self.assertEqual(bool(expected), modified)
                before = snapshot()
                state = self.check()
                self.assertTrue(state.known)
                self.assertEqual(state.modified, modified)
                self.assertEqual(before, snapshot())
        self.git("update-index", "--chmod=+x", "a.py")
        before = snapshot()
        self.assertTrue(self.check().staged)
        self.assertFalse(self.check().modified)
        self.assertEqual(before, snapshot())
        self.file.write_text("valor = 100")
        before = snapshot()
        state = self.check()
        self.assertTrue(state.known and state.staged and state.modified)
        self.assertEqual(before, snapshot())
        self.git("config", "core.fileMode", "quizás")
        self.assertFalse(self.check().known)

    def test_file_mode_respects_linked_worktree_override(self):
        linked = self.home / "otra"
        self.git("config", "core.fileMode", "true")
        self.git("config", "extensions.worktreeConfig", "true")
        self.git("worktree", "add", "-q", "--detach", linked, "HEAD")
        self.git("-C", linked, "config", "--worktree", "core.fileMode", "no")
        source = session.inspect(linked)
        self.file.chmod(0o755)
        (linked / "a.py").chmod(0o755)
        self.assertTrue(self.check().modified)
        self.assertEqual(self.git("-C", linked, "--no-optional-locks", "status", "--porcelain"), b"")
        index = Path(os.fsdecode(self.git("-C", linked, "rev-parse", "--absolute-git-dir"))) / "index"
        before = index.read_bytes(), index.stat().st_mtime_ns
        state = git_state.check(source)
        self.assertTrue(state.known)
        self.assertFalse(state.modified)
        self.assertEqual(before, (index.read_bytes(), index.stat().st_mtime_ns))
        (linked / "a.py").write_text("otro")
        self.assertTrue(git_state.check(source).modified)

    def test_no_project_helpers_index_writes_or_implicit_fetch(self):
        marker = self.home / "marker"
        script = self.home / "helper"
        script.write_text(f'#!/bin/sh\ntouch "{marker}"\n')
        script.chmod(0o700)
        self.git("config", "core.fsmonitor", str(script))
        self.git("config", "core.hooksPath", str(self.home))
        (self.home / "post-index-change").symlink_to(script)
        self.file.write_text("otro")
        index = self.repo / ".git/index"
        before = index.read_bytes(), index.stat().st_mtime_ns
        self.assertTrue(self.check().modified)
        (self.repo / ".gitattributes").write_text("*.py filter=fixture\n")
        self.git("config", "filter.fixture.clean", str(script))
        self.assertFalse(self.check().known)
        self.assertFalse(marker.exists())
        self.assertEqual(before, (index.read_bytes(), index.stat().st_mtime_ns))
        for key, value in session.diff.LOCAL_GIT_CONTROLS.items():
            self.assertEqual(session.diff.local_git_inspection_environment()[key], value)

    def test_replaced_git_directory_does_not_inherit_the_project(self):
        import shutil

        original = self.repo / ".git"
        original.rename(self.home / "apartado")
        shutil.copytree(self.home / "apartado", original)
        self.assertFalse(self.check().known)
        with self.assertRaises(ValueError):
            session.latest(self.source)
        with self.assertRaises(ValueError):
            session.prepare(self.source, ["a.py"], "Pregunta")

    def test_unknown_on_lost_root_corrupt_index_or_git_failure(self):
        with patch.object(subprocess, "Popen", side_effect=FileNotFoundError):
            self.assertFalse(self.check().known)
        (self.repo / ".git/index").write_bytes(b"corrupt")
        self.assertFalse(self.check().known)
        self.repo.rename(self.home / "movido")
        self.assertFalse(self.check().head)
        self.repo.mkdir()
        with self.assertRaises((ValueError, OSError)):
            session.prepare(self.source, ["a.py"], "Pregunta")
        self.assertFalse(self.check().known)
