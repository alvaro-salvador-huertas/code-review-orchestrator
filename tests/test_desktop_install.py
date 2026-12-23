"""Instalación local en un hogar temporal, sin Qt ni sesión de escritorio."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from process_environment import base_environment
from tools import install_desktop as desktop


ROOT = Path(__file__).resolve().parents[1]


class DesktopInstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.data = self.home / 'Datos ú "75%" $x \\ ` & ;'
        self.repo = self.home / "copia"
        self.launcher = self.data / desktop.ENTRY
        self.env = dict(base_environment(), HOME=str(self.home), XDG_DATA_HOME=str(self.data),
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.enterContext(patch.dict(os.environ, self.env))
        for name in desktop.FILES:
            target = self.repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        self.git("init", "-q", "--template=")

    def git(self, *args):
        return subprocess.check_output(["git", *args], env=self.env, cwd=self.repo,
                                       text=True, timeout=10).strip()

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", "commit", "-qm", "CRO")
        self.sha = self.git("rev-parse", "HEAD")
        self.root = self.data / "cro-desktop" / self.sha

    def install(self, python=Path(sys.executable)):
        desktop.install(self.repo, self.sha, python)

    def test_full_commit_and_regular_files_required(self):
        self.commit()
        for ref in ("HEAD", self.sha[:12], "../" + self.sha):
            with self.assertRaises(ValueError):
                desktop.install(self.repo, ref, Path(sys.executable))
        (self.repo / "cro").unlink()
        (self.repo / "cro").symlink_to("LICENSE")
        self.commit()
        with self.assertRaises(ValueError):
            self.install()
        self.assertFalse(self.data.exists())

    def test_from_commit_including_demo_and_removal_without_checkout(self):
        self.commit()
        (self.repo / "cro").write_text("raise RuntimeError('cambio local')")
        self.install()
        self.repo.rename(self.home / "otra copia")
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.launcher.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.launcher.parent.iterdir()), [self.launcher])
        self.assertIn("StartupWMClass=cro-gui", self.launcher.read_text())
        self.assertEqual(json.loads((self.root / desktop.MANIFEST).read_bytes())["commit"], self.sha)
        output = subprocess.check_output([sys.executable, "-EsB", self.root / "cro", "demo"],
                                         env=self.env, cwd=self.home, text=True, timeout=20)
        self.assertIn("+subtotal = 0", output)
        other = self.root.parent / "otra-version"
        other.write_text("original")
        preview = self.home / "vista.json"
        preview.write_text("privada")
        subprocess.run([sys.executable, "-B", self.root / "tools/install_desktop.py", "remove"],
                       env=self.env, cwd=self.home, check=True, timeout=10)
        self.assertFalse(self.launcher.exists())
        self.assertFalse(self.root.exists())
        self.assertEqual(other.read_text(), "original")
        self.assertEqual(preview.read_text(), "privada")

    def test_no_overwrites_no_links_and_no_recursive_removal(self):
        self.commit()
        self.launcher.parent.mkdir(parents=True)
        self.launcher.symlink_to(self.home / "ajeno")
        with self.assertRaises(FileExistsError):
            self.install()
        self.assertTrue(self.launcher.is_symlink())
        self.assertFalse(self.root.exists())
        self.launcher.unlink()
        self.install()
        with self.assertRaises(FileExistsError):
            self.install()
        entry = self.launcher.read_bytes()
        self.launcher.write_bytes(b"otra aplicacion")
        with self.assertRaises(ValueError):
            desktop.remove(self.root)
        self.assertEqual(self.launcher.read_bytes(), b"otra aplicacion")
        self.launcher.write_bytes(entry)
        extra = self.root / "conservar"
        original = self.root / "cro"
        original.rename(extra)
        original.symlink_to(extra)
        with self.assertRaises(ValueError):
            desktop.remove(self.root)
        original.unlink()
        shutil.copyfile(extra, original)
        desktop.remove(self.root)
        self.assertEqual(list(self.root.iterdir()), [extra])

    def test_desktop_arguments_reach_a_probe_literally(self):
        (self.repo / "cro").write_text(
            "import sys, pathlib\npathlib.Path('probe').write_text(repr(sys.argv))\n")
        self.commit()
        python = self.home / 'Python "á" $ ` & \\'
        python.symlink_to(sys.executable)
        self.install(python)
        command = self.launcher.read_text()
        self.assertIn("75%%", command)
        self.assertIn("Terminal=false", command)
        if shutil.which("desktop-file-validate"):
            subprocess.run(["desktop-file-validate", self.launcher], check=True, timeout=10)
        if shutil.which("gio"):
            subprocess.run(["gio", "launch", self.launcher], env=self.env, cwd=self.home,
                           check=True, timeout=10)
            probe = self.home / "probe"
            for _ in range(100):
                if probe.is_file() and probe.stat().st_size:
                    break
                time.sleep(0.02)
            self.assertEqual(probe.read_text(), repr([str(self.root / "cro"), "gui"]))
