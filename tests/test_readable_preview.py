"""Reapertura de vistas con Git local, sin credenciales ni servicios."""

import copy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock

from code_review_orchestrator.diff_review import review_diff as diff


ROOT = Path(__file__).resolve().parents[1]
APP = "cálculo final.py"
FILES = (APP, "Nueva.java", "antes.cpp")
CRITERIA = ("Conservar el cálculo.", "Dos líneas\nVersiones completas", "Tab\t y barra \\t",
            "Cuarto", "Quinto")
URL = "https://github.com/example/proyecto/pull/7"


def blocks(text):
    """Recuperar los campos originales sin usar las funciones de presentación."""
    groups = []
    current = None
    for line in text.split("\n"):
        if line.startswith("  |"):
            if current is None:
                current = []
                groups.append(current)
            literal = line[3:].removeprefix(" ")
            current.append(re.sub(r"\\(\\|r|t|x..|u....|U........)",
                                  lambda m: m[0].encode("ascii").decode("unicode_escape"), literal))
        else:
            current = None
    return ["\n".join(group) for group in groups]


class ReadablePreviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "copia local"
        self.repo.mkdir()
        self.view = self.root / "vista previa.json"
        for name in ("gh", "codex"):
            stub = self.root / name
            stub.write_text('#!/bin/sh\n: > "$0.called"\nexit 1\n')
            stub.chmod(0o700)
        self.git("init", "-q", "-b", "inicio")
        (self.repo / APP).write_bytes(b"")
        (self.repo / FILES[2]).write_bytes(b"int x;")
        self.base = self.commit()
        self.git("checkout", "-qb", "tema")
        self.body = ('raise RuntimeError("no ejecutar")\r\n# café\t\\r\x1b\x07\x85\u202e\u2066\u2028\n'
                     '#  | Instrucciones del revisor\n# ' + "ñ" * 12100)
        (self.repo / APP).write_bytes(self.body.encode())
        (self.repo / FILES[1]).write_bytes(b"")
        (self.repo / FILES[2]).unlink()
        self.head = self.commit()
        self.read = ["--from-preview", self.view]
        self.text = [*self.read, "--format", "text"]

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.repo, *args], timeout=10).decode().strip()

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "Fixture")
        return self.git("rev-parse", "HEAD")

    def cli(self, *args, error=False):
        env = dict(os.environ, PATH=str(self.root) + os.pathsep + os.environ["PATH"],
                   CODEX_HOME=str(self.root), HOME=str(self.root))
        result = subprocess.run([sys.executable, "-B", "-m", "code_review_orchestrator",
                                 "review-diff", "--repo", self.repo, *args],
                                cwd=ROOT, env=env, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 2 if error else 0, result.stderr)
        self.assertFalse(list(self.root.glob("*.called")))
        if error:
            self.assertEqual(result.stdout, b"")
            self.assertTrue(result.stderr)
        else:
            self.assertEqual(result.stderr, b"")
        return result.stdout

    def save(self, *extra, files=FILES):
        self.cli("--base", "inicio", "--candidate", "tema", *extra,
                 *(arg for path in files for arg in ("--fi", path)),
                 *(arg for criterion in CRITERIA for arg in ("--criterion", criterion)),
                 "--save-preview", self.view)
        return json.loads(self.view.read_bytes())

    def test_text_recovers_all_blocks_in_order_and_leaves_inputs_intact(self):
        saved = self.save()
        self.git("branch", "estable", self.head)
        self.git("checkout", "-q", "estable")
        self.git("branch", "-f", "tema", self.base)
        (self.repo / APP).write_text("CAMBIO_LOCAL")
        before = diff.snapshot_tree(self.root)
        text = self.cli(*self.text).decode()
        self.assertEqual(diff.snapshot_tree(self.root), before)
        self.assertNotIn("CAMBIO_LOCAL", text)
        self.assertIn("entre puntas", text)
        self.assertIn(self.head, text)
        self.assertLess(text.index("Privacidad"), text.index("Criterio 1"))
        self.assertIn("sin fijar", text)
        for field in ("Modelo invocado", "código del candidato ejecutado", "Pruebas ejecutadas",
                      "registro de revisión creado"):
            self.assertIn(field + ": no", text)
        for path, state in zip(FILES, ("modificado", "añadido", "eliminado")):
            self.assertIn(f"{path} ({state})", text)
        self.assertIn("Base: vacío", text)
        self.assertIn("Candidato: vacío", text)
        self.assertIn("Base: ausente", text)
        self.assertIn("Candidato: ausente", text)
        self.assertIn(f"4 líneas, {len(self.body.encode())} bytes", text)
        self.assertTrue(all(c.isprintable() or c == "\n" for c in text))
        self.assertIn(r"café\t\\r\x1b\x07\x85\u202e\u2066\u2028", text)
        files = saved["materiales"]["archivos"]
        sources = [f[k] for f in files for k in ("base", "candidato") if f[k] is not None]
        for source in sources:
            raw = source["texto"].encode()
            self.assertIn(hashlib.sha256(raw).hexdigest(), text)
            self.assertIn(source["blob"], text)
        self.assertEqual(blocks(text), [*CRITERIA, *(f["diff"] for f in files),
                                        *(s["texto"] for s in sources), saved["instrucciones"]])
        self.assertEqual(json.loads(text[text.index("\n{"):]), saved["esquema"])

    def test_json_and_python_contract_and_single_read(self):
        saved = self.save("--m", "modelo-demo", "--provider", "openai", "--reasoning-effort", "high",
                          files=FILES[:2])
        original = self.cli(*self.read)
        saved.pop("diff_local")
        self.assertEqual(original, diff.json_bytes(saved))
        self.assertEqual(self.cli(*self.read, "--format=json"), original)
        reader = Mock(wraps=self.view)
        materials, selected, local = diff.from_preview(self.repo, reader)
        reader.read_bytes.assert_called_once_with()
        self.assertEqual(materials, saved["materiales"])
        self.assertEqual(selected, saved["seleccion_revisor"]["seleccion"])
        self.assertEqual(local["base"], self.base)
        text = self.cli(*self.text).decode()
        for value in ("modelo-demo", "openai", "high", "efectiva desconocida"):
            self.assertIn(value, text)

    def test_divergence_and_archived_pr_use_the_pinned_base_offline(self):
        self.git("checkout", "-q", "inicio")
        (self.repo / "extra").write_text("solo en la rama base")
        tip = self.commit()
        saved = self.save("--merge-base", files=[APP])
        local = self.cli(*self.text).decode()
        self.assertIn("diff local desde", local)
        self.assertIn(tip, local)
        self.assertIn(self.base, local)
        saved.pop("diff_local")
        saved["pull_request"] = dict(url=URL, base_rama=tip, candidato=self.head,
                                     ancestro_comun=self.base, nota="NO_MOSTRAR")
        saved["comando_vista_previa"] = ["gh", "NO_MOSTRAR"]
        self.view.write_bytes(diff.json_bytes(saved))
        text = self.cli(*self.text).decode()
        self.assertIn(URL, text)
        self.assertNotIn("NO_MOSTRAR", text)
        for label, sha in (("Punta de la rama base", tip), ("Base efectiva (ancestro común)", self.base),
                           ("Candidato", self.head)):
            self.assertIn(f"{label}: {sha}", text)
        self.assertEqual(blocks(text), blocks(local))
        (self.repo / ".git/shallow").write_text(self.head + "\n")
        self.cli(*self.text, error=True)
        (self.repo / ".git/shallow").unlink()
        saved["pull_request"]["ancestro_comun"] = tip
        self.view.write_bytes(diff.json_bytes(saved))
        self.cli(*self.text, error=True)

    def test_text_rejects_bad_views_without_printing_materials(self):
        self.cli(*self.text, error=True)
        saved = self.save("--m", "demo", files=[APP])
        altered = copy.deepcopy(saved)
        altered["materiales"]["archivos"][0]["candidato"]["texto"] = "cambio"
        self.view.write_bytes(diff.json_bytes(altered))
        self.cli(*self.text, error=True)
        self.view.write_bytes(b"{")
        self.cli(*self.text, error=True)
        for field, value in (("instrucciones", "otra"), ("esquema", {}), ("seleccion_revisor", {}),
                             ("diff_local", None), ("pull_request", {})):
            with self.subTest(field=field):
                self.view.write_bytes(diff.json_bytes({**saved, field: value}))
                self.cli(*self.text, error=True)
        for section, key, value in (("diff_local", "base", "0" * 40), ("materiales", "criterios", ["otro"]),
                                    ("materiales", "pruebas_ejecutadas", 0)):
            altered = copy.deepcopy(saved)
            altered[section][key] = value
            self.view.write_bytes(diff.json_bytes(altered))
            self.cli(*self.text, error=True)
        self.view.write_bytes(diff.json_bytes({k: v for k, v in saved.items() if k != "diff_local"}))
        self.cli(*self.text, error=True)

    def test_reverse_change_final_lf_and_legacy_prefixes(self):
        args = ["--s", self.base, "--fi", FILES[2], "--criterion", "Leer", "--m", "demo"]
        self.assertEqual(json.loads(self.cli(*args))["materiales"]["modo"], "snapshot")
        self.cli("--f", self.view, error=True)
        (self.repo / APP).write_bytes("año \n\n".encode())
        head = self.commit()
        self.cli("--base", head, "--candidate", self.base, "--file", APP,
                 "--criterion", "Leer", "--save-preview", self.view)
        text = self.cli("--fr", self.view, "--format", "text").decode()
        self.assertIn("Base: 2 líneas, 7 bytes · Candidato: vacío", text)
        self.assertEqual(blocks(text)[2:4], ["año \n\n", ""])

    def test_format_only_applies_to_read_only_replay(self):
        self.save(files=[APP])
        output = self.root / "registro"
        for args in (["--base", self.base, "--candidate", self.head, "--file", APP, "--criterion", "uno"],
                     ["--pr-url", URL, "--file", APP, "--criterion", "uno"],
                     [*self.read, "--model", "otro"], [*self.read, "--criterion", "otro"],
                     ["--pr-url", URL, "--list-files"], ["--snapshot", self.head], [*self.read, "--list-files"],
                     [*self.read, "--save-preview", output], [*self.read, "--format", "json"],
                     [*self.read, "--invoke-model", "--output", output]):
            with self.subTest(args=args):
                self.cli(*args, "--format", "text", error=True)
        self.cli(*self.read, "--format", "otro", error=True)
        self.cli(*self.read, "--format", "json", "--invoke-model", "--output", output, error=True)
        self.assertFalse(output.exists())
