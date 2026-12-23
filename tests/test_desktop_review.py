"""Contrato del escritorio sin Qt, red, proveedor ni ejecutable real de Codex."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from code_review_orchestrator.desktop import review, session
from code_review_orchestrator.diff_review import review_diff as diff, reviewer_configuration as config
from evals.compare_review_runs.fixtures import git_fixture, response_for
from process_environment import base_environment

if __package__:
    from . import test_reviewer_configuration as stub
else:
    import test_reviewer_configuration as stub


QUESTION = ("¿Las nuevas pruebas cubren correctamente los cambios introducidos en abstention.py? "
            "Identifica posibles regresiones, casos límite sin comprobar e inconsistencias "
            "entre la implementación y las pruebas.")
PATHS = ["tests/test_abstention.py", "abstention.py", "antiguo.py"]


class DesktopReviewTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.bin = self.root / "bin"
        self.bin.mkdir(mode=0o700)
        self.fake = self.bin / "codex"
        self.calls = self.root / "calls.jsonl"
        self.events = self.root / "events.json"
        self.events.write_text("[]")
        # No heredar cuentas ni PATH del equipo, ni siquiera si se pierde el doble.
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(self.root), "PATH": str(self.bin), "TMPDIR": str(self.root),
            "CODEX_HOME": str(self.root / ".codex"), "LC_ALL": "C.UTF-8",
        }, clear=True))
        self.repo = self.root / "proyecto"
        storage = self.root / "objetos.git"
        self.marker = self.root / "ejecutado"
        self.ids = git_fixture(storage, [
            ({"abstention.py": "return_value = 1\n", "antiguo.py": "x = 0\n"}, None),
            ({"abstention.py": "return_value = 2\n",
              PATHS[0]: f"from pathlib import Path\nPath({str(self.marker)!r}).touch()\n",
              "README.md": "fuera", "extra.py": "sin seleccionar"}, 1),
            ({"abstention.py": "POSTERIOR"}, 2),
        ])
        self.git(storage, "worktree", "add", "-q", "--detach", self.repo, self.ids[2])
        self.view = session.prepare(session.inspect(self.repo), PATHS, QUESTION)
        self.configure()

    def git(self, directory, *args):
        subprocess.run(["git", "-C", directory, *args], check=True, timeout=10,
                       env=dict(base_environment(), HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1"))

    def configure(self, findings=(), *, help_text=stub.HELP, insert=""):
        stub.ReviewerConfigurationTests.configure_fake(
            self, help_text, findings=findings, capture_inputs=True)
        if insert:
            self.fake.write_text(self.fake.read_text().replace(
                "prompt = sys.stdin.buffer.read()", insert + "\nprompt = sys.stdin.buffer.read()"))

    def run_attempt(self):
        return review.execute(review.freeze(self.view), self.fake)

    def test_exact_inputs_pinned_commits_one_use_and_cli_equivalence(self):
        self.git(self.repo, "switch", "-q", "--detach", self.ids[3])
        (self.repo / "abstention.py").write_text("SIN COMMIT")
        hits = response_for(self.view.materials, [
            (PATHS[0], 2, "Alta"), (PATHS[1], 1, "Cambio"), (PATHS[2], 1, "Baja", "base"),
        ])["hallazgos"]
        self.configure(hits)
        attempt = review.freeze(self.view)
        self.assertEqual((attempt.criterion, attempt.paths), (QUESTION, tuple(PATHS)))
        self.assertIs(attempt.session, self.view)
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(lambda _: review.execute(attempt, self.fake), range(2)))
        self.assertCountEqual([x.status for x in outcomes], ["available", "rejected"])
        report, = [x for x in outcomes if x.status == "available"]
        self.assertEqual(report.findings, hits)
        self.assertEqual(report.requested, attempt.requested)
        self.assertEqual(report.sent, [])
        self.assertEqual(set(report.effective.values()), {"no consta"})
        self.assertEqual(report.record.parent.parent, self.root)
        self.assertEqual([report.record.parent], list(self.root.glob("cro-revision-*")))
        for directory in (report.record, report.record.parent):
            self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
        calls = stub.ReviewerConfigurationTests.calls_read(self)
        self.assertEqual(calls[:2], [["--version"], ["exec", "--help"]])
        self.assertEqual(len(calls), 3)
        self.assertFalse(Path(calls[-1][calls[-1].index("--cd") + 1]).exists())
        self.assertFalse(self.marker.exists())
        received = json.loads((self.root / "recibido.json").read_bytes())
        doc = json.loads(attempt.data)
        self.assertEqual(received, {k: doc[k] for k in ("materiales", "instrucciones", "esquema")})
        self.assertEqual(received["materiales"]["criterios"], [QUESTION])
        self.assertEqual([f["archivo"] for f in received["materiales"]["archivos"]], PATHS)
        self.assertNotIn("POSTERIOR", str(received))
        self.assertNotIn("SIN COMMIT", str(received))
        self.assertNotIn("sin seleccionar", str(received))
        self.assertFalse(list(self.root.glob("cro-vista-*")))

        output = self.root / "cli"
        result = subprocess.run([sys.executable, "-B", "-m", "code_review_orchestrator",
                                 "review-diff", "--repo", self.repo, "--from-preview", session.save(self.view),
                                 "--invoke-model", "--output", output],
                                cwd=stub.PROJECT, check=True, timeout=15, capture_output=True)
        self.assertEqual(json.loads(result.stdout)["estado"], "informe_disponible")
        for name in ("materiales.json", "respuesta.schema.json", "instrucciones.txt"):
            self.assertEqual((output / name).read_bytes(), (report.record / name).read_bytes())
        cli, desktop = [json.loads((d / "resultado.json").read_bytes()) for d in (output, report.record)]
        for doc in (cli, desktop):
            # La ubicación de los procesos y sus relojes difieren entre ejecuciones.
            agent = doc.pop("revisor")
            self.assertEqual((agent["estado"], agent["invocaciones"], agent["codigo_salida"]),
                             ("finalizada", 1, 0))
        self.assertEqual(cli, desktop)

    def test_empty_report_with_explicit_settings_and_only_attested_effective_values(self):
        doc = json.loads(self.view.data)
        selected = config.selection(model="fixture-model", reasoning_effort="high", provider="openai")
        doc["seleccion_revisor"] = config.frozen_document(selected)
        data = diff.json_bytes(doc)
        preview, _, local, pr = diff.validate_preview_bytes(self.repo, data)
        self.view = replace(self.view, data=data, text=diff.preview_text(preview, selected, local, pr))
        self.events.write_text(json.dumps([
            {"type": "session_configured", "model_provider": "IGNORAR"},
            {"type": "response.completed", "response": {"model": "fixture-served"}},
        ]))
        report = self.run_attempt()
        self.assertEqual((report.status, report.findings), ("available", []))
        self.assertIn("Fixture", report.summary)
        self.assertEqual(report.requested, config.requested(selected))
        self.assertEqual(report.sent, config.options(selected))
        self.assertEqual(report.effective,
                         {"modelo": "fixture-served", "proveedor": "no consta", "esfuerzo": "no consta"})

    def test_demo_requires_its_real_line_and_history_has_no_authorization(self):
        history = session.reopen(self.repo, session.save(self.view))
        demo = session.demo()
        for view in (history, demo, session.inspect(self.repo)):
            with self.assertRaises(ValueError):
                review.freeze(view)
        with self.assertRaises(ValueError):
            review.example(self.view)
        report = review.example(demo)
        self.assertEqual(report.message, "Ejemplo simulado · sin IA · sin envío")
        self.assertEqual(report.findings[0]["evidencia"], "subtotal = 0")
        self.assertIsNone(report.record)
        demo.materials["archivos"][0]["candidato"]["texto"] = "otro"
        with self.assertRaises(ValueError):
            review.example(demo)
        self.assertFalse(self.calls.exists())
        self.assertFalse(list(self.root.glob("cro-revision-*")))

    def test_altered_view_missing_history_or_lost_root_rejected_before_codex(self):
        doc = json.loads(self.view.data)
        doc["instrucciones"] = "OTRAS"
        with self.assertRaises(ValueError):
            review.freeze(replace(self.view, data=diff.json_bytes(doc)))
        attempts = [review.freeze(self.view) for _ in range(4)]
        self.view.materials["archivos"].reverse()
        self.assertEqual(review.execute(attempts[0], self.fake).status, "rejected")
        self.view.materials["archivos"].reverse()
        self.assertEqual(review.execute(attempts[0], self.fake).status, "rejected")
        excluded = self.view.scope["excluidas"].pop()
        self.assertEqual(review.execute(attempts[1], self.fake).status, "rejected")
        self.view.scope["excluidas"].append(excluded)
        objects = self.root / "objetos.git/objects"
        objects.rename(self.root / "objetos-apartados")
        objects.mkdir()
        session.require_root(self.repo)
        self.assertEqual(review.execute(attempts[2], self.fake).status, "rejected")
        (self.repo / ".git").rename(self.repo / "desconectado")
        self.assertEqual(review.execute(attempts[3], self.fake).status, "rejected")
        self.assertFalse(self.calls.exists())
        self.assertFalse(list(self.root.glob("cro-revision-*")))

    def test_invalid_citation_line_response_or_record_cannot_be_presented(self):
        hit, = response_for(self.view.materials, [(PATHS[1], 1, "Cambio")])["hallazgos"]
        for invalid in (dict(hit, evidencia="OTRA"), dict(hit, linea=2), {"mal": True}):
            with self.subTest(invalid=invalid):
                self.configure([invalid])
                report = self.run_attempt()
                self.assertEqual((report.status, report.findings), ("technical", []))
        self.configure(insert="Path(args[args.index('--output-last-message') + 1]).write_text('{')\nsys.exit(0)")
        self.assertEqual(self.run_attempt().status, "technical")
        original = diff.run_review

        def alter_materials(materials, record, **kwargs):
            result = original(materials, record, **kwargs)
            (record / "materiales.json").write_text("{}")
            return result

        self.configure([hit])
        with patch.object(diff, "run_review", side_effect=alter_materials):
            report = self.run_attempt()
        self.assertEqual((report.status, report.findings), ("technical", []))

    def test_missing_incompatible_authentication_timeout_and_interrupted(self):
        self.assertEqual(review.execute(review.freeze(self.view), None).status, "technical")
        self.assertFalse(self.calls.exists())
        self.configure(help_text="sin soporte")
        report = self.run_attempt()
        self.assertEqual(report.status, "technical")
        self.assertIn("incompatible", report.message)
        self.assertFalse((report.record / "reserva.json").exists())
        self.configure(insert="sys.exit('ERROR_AUTENTICACIÓN_PRIVADO')")
        report = self.run_attempt()
        self.assertEqual(report.status, "technical")
        self.assertIn("sesión", report.message)
        self.assertNotIn("PRIVADO", report.message)
        self.configure(insert="import time; time.sleep(10)")
        with patch.object(diff, "TIMEOUT", 0.3):
            self.assertEqual(self.run_attempt().status, "timeout")

        communicate = subprocess.Popen.communicate

        def interrupt(process, *args, **kwargs):
            if "--output-last-message" in process.args and kwargs.get("input") is not None:
                raise KeyboardInterrupt
            return communicate(process, *args, **kwargs)

        with patch.object(subprocess.Popen, "communicate", interrupt):
            report = self.run_attempt()
        self.assertEqual(report.status, "interrupted")
        self.assertEqual(json.loads((report.record / "resultado.json").read_bytes())["estado"],
                         "interrumpida")

    def test_locator_rejects_project_relative_or_shared_code_and_handles_nvm(self):
        self.assertEqual(review.locate(self.repo), self.fake)
        bait = self.repo / "codex"
        bait.write_text("#!/bin/sh\nexit 1\n")
        bait.chmod(0o700)
        for candidate in (bait, Path("codex"), self.bin / "otra"):
            self.assertIsNone(review.locate(self.repo, candidate))
        self.fake.chmod(0o707)
        self.assertIsNone(review.locate(self.repo))
        self.fake.rename(self.root / "anterior")
        self.fake.symlink_to(bait)
        self.assertIsNone(review.locate(self.repo))
        os.environ["PATH"] = str(self.repo) + ":."
        nvm = self.root / ".nvm/versions/node/v1/bin"
        nvm.mkdir(mode=0o700, parents=True)
        self.fake = nvm / "codex"
        self.configure()
        target = self.root / "codex.js"
        self.fake.rename(target)
        self.fake.symlink_to(target)
        target.write_text(target.read_text().replace(f"#!{sys.executable}", "#!/usr/bin/env node"))
        node = nvm / "node"
        node.write_text(f"#!{sys.executable}\nimport os, sys\n"
                        "os.execv(sys.executable, [sys.executable, *sys.argv[1:]])\n")
        node.chmod(0o700)
        self.assertEqual(review.locate(self.repo), self.fake)
        target.chmod(0o775)
        with patch.object(review, "_personal_group", return_value=None):
            self.assertIsNone(review.locate(self.repo))
        with patch.object(review, "_personal_group", return_value=target.stat().st_gid):
            self.assertEqual(review.locate(self.repo), self.fake)
        target.chmod(0o700)
        self.assertFalse(self.calls.exists())
        self.assertEqual(self.run_attempt().status, "available")
        self.assertEqual(os.environ["PATH"], str(self.repo) + ":.")
