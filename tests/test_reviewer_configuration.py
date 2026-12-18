"""CLI y campaña completas con ejecutable local; ninguna llamada a modelos."""

import copy
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
import errno
from functools import partial
import io
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from case_evidence import digest, snapshot_tree
import evaluate_review_diff as evaluation
from code_review_orchestrator.planning import plan_pr_review
import review_case
from code_review_orchestrator.diff_review import review_diff
from code_review_orchestrator.diff_review import reviewer_configuration as configuration

# unittest carga este módulo como tests.* por ruta y como módulo suelto con discover -s tests.
if __package__:
    from .test_review_diff import shallow_pr_clone
else:
    from test_review_diff import shallow_pr_clone


PROJECT = Path(__file__).resolve().parents[1]
CLI = (sys.executable, "-B", "-m", "code_review_orchestrator")
HELP = ("--model --config --sandbox read-only --cd --skip-git-repo-check "
        "--ephemeral --json --output-last-message --output-schema")
SELECTED = {"model": "fixture-model", "provider": "fixture_provider", "reasoning_effort": "high"}


class ReviewerConfigurationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="reviewer-config-fixture-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "source"
        self.source.mkdir()
        for name in evaluation.SOURCES:
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((PROJECT / name).read_bytes())
        self.git(self.source, "init", "-q", "--template=")
        self.git(self.source, "add", ".")
        self.git(self.source, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "Fixture")
        self.repo = self.root / "project"
        self.cli = [*CLI, "review-diff", "--repo", str(self.repo)]
        self.repo.mkdir()
        self.git(self.repo, "init", "-q", "--template=")
        (self.repo / "app.py").write_text("value = 1\n")
        self.base = self.commit()
        (self.repo / "app.py").write_text("value = 2\n")
        self.head = self.commit()
        self.home = self.root / "codex-home"
        self.home.mkdir()
        (self.home / "config.toml").write_text(
            '[model_providers.fixture_provider]\n'
            'name = "Fixture"\nbase_url = "https://example.invalid/v1"\n'
            'api_key = "PRIVATE_CONFIG_VALUE"\n')
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.fake = self.bin / "codex"
        self.calls = self.root / "calls.jsonl"
        self.events = self.root / "events.json"
        self.events.write_text(json.dumps([
            {"type": "session_configured", "model": "declared-only", "model_provider": "declared",
             "reasoning_effort": "high"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "PRIVATE_EVENT_VALUE"}},
        ]))
        self.configure_fake()
        self.environment = patch.dict(os.environ, {
            "PATH": str(self.bin) + os.pathsep + os.environ.get("PATH", ""),
            "CODEX_HOME": str(self.home),
            "PYTHONPATH": str(PROJECT),
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def git(self, repo, *args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True)

    def commit(self):
        self.git(self.repo, "add", ".")
        self.git(self.repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "Fixture")
        return self.git(self.repo, "rev-parse", "HEAD").strip()

    def configure_fake(self, help_text=HELP, *, findings=(), capture_inputs=False, plan=None):
        response = json.dumps(plan if plan is not None else {"resumen": "Fixture sin modelos.", "hallazgos": findings})
        self.fake.write_text(
            f"#!{sys.executable}\n"
            "import json,sys\nfrom pathlib import Path\n"
            "args = sys.argv[1:]\n"
            f"with Path({str(self.calls)!r}).open('a') as stream:\n"
            "    stream.write(json.dumps(args)+'\\n')\n"
            "if args == ['--version']:\n"
            "    print('fixture-codex 1.0'); sys.exit(0)\n"
            "if args == ['exec','--help']:\n"
            f"    print({help_text!r}); sys.exit(0)\n"
            "assert args[:3] == ['exec','--sandbox','read-only']\n"
            "for required in ('approval_policy=\"never\"','web_search=\"disabled\"','features.multi_agent=false'):\n"
            "    assert required in args\n"
            "assert '--ephemeral' in args and '--json' in args\n"
            "prompt = sys.stdin.buffer.read()\n"
            f"if {capture_inputs!r}:\n"
            "    inputs = {'instrucciones': prompt.decode(),"
            " 'materiales': json.loads(Path('materiales.json').read_bytes()),"
            " 'esquema': json.loads(Path('respuesta.schema.json').read_bytes())}\n"
            f"    Path({str(self.root / 'recibido.json')!r}).write_text(json.dumps(inputs))\n"
            f"if {plan is not None!r}:\n"
            "    inputs = {'prompt': json.loads(prompt), 'cwd': str(Path.cwd()),"
            " 'ficheros': sorted(p.name for p in Path.cwd().iterdir()),"
            " 'esquema': json.loads(Path('respuesta.schema.json').read_bytes())}\n"
            f"    Path({str(self.root / 'planificador.json')!r}).write_text(json.dumps(inputs))\n"
            "final = Path(args[args.index('--output-last-message')+1])\n"
            f"final.write_text({response!r})\n"
            f"for event in json.loads(Path({str(self.events)!r}).read_text()):\n"
            "    print(json.dumps(event),flush=True)\n"
        )
        self.fake.chmod(0o700)

    def calls_read(self):
        return [json.loads(line) for line in self.calls.read_text().splitlines()] if self.calls.exists() else []

    def review_command(self, output=None, options=None):
        command = [*CLI, "review-diff",
                   "--repo", str(self.repo), "--base", self.base, "--candidate", self.head,
                   "--file", "app.py", "--criterion", "Conservar el valor."]
        for key, value in (options or {}).items():
            command += ["--" + key.replace("_", "-"), value]
        if output is not None:
            command += ["--invoke-model", "--output", str(output)]
        return command

    def prepare(self, name="experiment", **options):
        path = self.root / name
        evaluation.prepare(path, root=self.source, **options)
        return path

    def run_campaign(self, experiment):
        with patch.object(review_case, "CODEX_EXECUTABLE", str(self.fake)):
            return evaluation.run(experiment, root=self.source)

    def saved_pr(self, *, select_reviewer=False):
        self.git(self.repo, "checkout", "-qb", "advanced", self.base)
        (self.repo / "app.py").write_text("base_only = 3\n")
        advanced = self.commit()
        return self.pr_preview(advanced, self.head, select_reviewer=select_reviewer)

    def pr_cli(self, branch_base, candidate):
        gh = self.bin / "gh"
        gh.write_text(f"#!/bin/sh\necho {branch_base}\necho {candidate}\n")
        gh.chmod(0o700)
        return self.cli + ["--pr-url", "https://github.com/example/project/pull/7"]

    def pr_command(self, branch_base, candidate, *, select_reviewer=False):
        args = self.pr_cli(branch_base, candidate)
        args += ["--file", "app.py", "--criterion=--output debe preservar el registro"]
        if select_reviewer:
            args += ["--model", SELECTED["model"], "--provider", SELECTED["provider"],
                     "--reasoning-effort", SELECTED["reasoning_effort"]]
        return args

    def pr_preview(self, branch_base, candidate, *, select_reviewer=False):
        command = self.pr_command(branch_base, candidate, select_reviewer=select_reviewer)
        saved = json.loads(subprocess.run(command, check=True, capture_output=True).stdout)
        self.assertEqual(saved["materiales"]["commit_base"], self.base)
        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        return saved, self.cli + ["--from-preview", str(self.root / "preview.json")]

    def java_reservas(self):
        manager = self.repo / "GestorReservas.java"
        manager.write_text("class GestorReservas {}\n")
        base = self.commit()
        reserva = "record Reserva(String palco, String fecha) {}\n"
        (self.repo / "Reserva.java").write_text(reserva)
        manager.write_text("class GestorReservas {\n"
                           "    private final java.util.List<Reserva> reservas = new java.util.ArrayList<>();\n"
                           "    boolean reservar(Reserva reserva) {\n"
                           "        return reservas.add(reserva);\n"
                           "    }\n}\n")
        head = self.commit()
        return base, head, manager, reserva

    def test_java_pr_lists_saves_and_reviews_reservas_offline(self):
        base, head, manager, reserva = self.java_reservas()
        pr = self.pr_cli(base, head)
        listing = json.loads(subprocess.run(pr + ["--list-files"], check=True, capture_output=True).stdout)
        self.assertEqual(listing["archivos"], [{"ruta": manager.name, "estado": "modificado"},
                                              {"ruta": "Reserva.java", "estado": "añadido"}])

        criterion = "Comprueba si se puede reservar dos veces el mismo palco para la misma fecha"
        path = self.root / "vista.json"
        subprocess.run(pr + ["--file", manager.name, "--file", "Reserva.java", "--criterion", criterion,
                             "--save-preview", str(path)], check=True, capture_output=True)
        saved = json.loads(path.read_bytes())
        self.assertTrue(saved["instrucciones"].startswith("Revisa un cambio de Java ya escrito."))
        self.assertEqual(saved["materiales"]["criterios"], [criterion])
        modified, added = saved["materiales"]["archivos"]
        self.assertEqual(modified["base"]["texto"], "class GestorReservas {}\n")
        self.assertEqual(modified["candidato"]["texto"], manager.read_text())
        self.assertIsNone(added["base"])
        self.assertEqual(added["candidato"], {"blob": self.git(self.repo, "rev-parse", head + ":Reserva.java").strip(),
                                            "sha256": digest(reserva.encode()), "texto": reserva})

        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        replay = self.cli + ["--from-preview", str(path)]
        reopened = json.loads(subprocess.run(replay, check=True, capture_output=True).stdout)
        expected = {key: saved[key] for key in ("materiales", "instrucciones", "esquema")}
        self.assertEqual({key: reopened[key] for key in expected}, expected)
        self.assertEqual(self.calls_read(), [])
        finding = {"archivo": manager.name, "lado": "candidato", "linea": 4, "evidencia": "reservas.add(reserva)",
                   "impacto": "La lista admite dos reservas iguales.",
                   "comprobacion": "Reservar el mismo palco y fecha dos veces."}
        self.configure_fake(findings=[finding], capture_inputs=True)
        output = self.root / "informe"
        subprocess.run(replay + ["--invoke-model", "--output", str(output)], check=True, capture_output=True)
        self.assertEqual(json.loads((self.root / "recibido.json").read_bytes()), expected)
        result = json.loads((output / "resultado.json").read_bytes())
        self.assertEqual(result["estado"], "informe_disponible")
        self.assertEqual(result["respuesta"]["hallazgos"], [finding])
        self.assertFalse((self.bin / "gh.called").exists())

    def planning_commands(self, base, head, request):
        url = self.pr_cli(base, head)[-1]
        proposal, preview = self.root / "propuesta.json", self.root / "vista.json"
        cli = [*CLI, "plan-pr-review"]
        repo = ["--repo", str(self.repo)]
        propose = cli + ["propose", *repo, "--pr-url", url, "--request", request,
                         "--save-proposal", str(proposal)]
        prepare = cli + ["preview", *repo, "--from-proposal", str(proposal), "--save-preview", str(preview)]
        return propose, prepare, proposal, preview

    def informes_con_espacios(self):
        names = ("src diario/informe final.py", "src diario/informe  final.py")
        (self.repo / "src diario").mkdir()
        for i, name in enumerate(names, 1):
            (self.repo / name).write_text(f"valor = {i}\n")
        base = self.commit()
        for i, name in enumerate(names, 1):
            (self.repo / name).write_text(f"valor = {10 * i}\n")
        return names, base, self.commit()

    def test_spaced_diff_paths_list_select_and_replay_literally(self):
        names, base, head = self.informes_con_espacios()
        saved_views = []
        for origin, cmd in (("local", self.cli + ["--base", base, "--candidate", head]),
                            ("pr", self.pr_cli(base, head))):
            listing = json.loads(subprocess.check_output(cmd + ["--list-files", "--reviewable-only"]))
            self.assertEqual(listing["archivos"], [{"ruta": n, "estado": "modificado"} for n in sorted(names)])
            for i, name in enumerate(names):
                with self.subTest(origin=origin, name=name):
                    dest = self.root / f"{origin}-{i}.json"
                    args = ["--file", name, "--criterion", "Comprueba el valor."]
                    subprocess.run(cmd + args + ["--save-preview", str(dest)], check=True, capture_output=True)
                    view = json.loads(dest.read_bytes())
                    entry, = view["materiales"]["archivos"]
                    self.assertEqual(entry["archivo"], name)
                    self.assertEqual(entry["diff"].splitlines()[:2], [f"--- a/{name}", f"+++ b/{name}"])
                    for side, sha in (("base", base), ("candidato", head)):
                        blob = self.git(self.repo, "rev-parse", f"{sha}:{name}").strip()
                        self.assertEqual(entry[side]["blob"], blob)
                        self.assertEqual(entry[side]["texto"], self.git(self.repo, "cat-file", "blob", blob))
                    if origin == "pr":
                        self.assertEqual(view["comando_vista_previa"][-len(args):], args)
                    else:
                        self.assertEqual(view["diff_local"]["archivos"], [name])
                    saved_views.append((dest, view))

        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        for dest, saved in saved_views:
            replay = json.loads(subprocess.check_output(self.cli + ["--from-preview", str(dest)]))
            for field in ("materiales", "instrucciones", "esquema"):
                self.assertEqual(replay[field], saved[field])
        self.assertFalse((self.bin / "gh.called").exists())

    def test_planner_and_reviewer_keep_double_space_in_selected_path(self):
        names, base, head = self.informes_con_espacios()
        name = names[1]
        plan = {"archivos": [name], "criterios": ["Comprueba el valor."], "pregunta": None}
        self.configure_fake(plan=plan)
        propose, preview, proposal, saved = self.planning_commands(base, head, "Revisa el segundo informe.")
        subprocess.run(propose + ["--invoke-planner"], check=True, capture_output=True)
        self.assertEqual(json.loads(proposal.read_bytes())["plan"], plan)
        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        subprocess.run(preview, check=True, capture_output=True)
        entry, = json.loads(saved.read_bytes())["materiales"]["archivos"]
        self.assertEqual(entry["archivo"], name)
        self.assertEqual(entry["candidato"]["blob"], self.git(self.repo, "rev-parse", f"{head}:{name}").strip())
        self.assertEqual(entry["candidato"]["texto"], "valor = 20\n")

        finding = {"archivo": name, "lado": "candidato", "linea": 1, "evidencia": "valor = 20",
                   "impacto": "Cambia el valor exportado.", "comprobacion": "Comparar el valor anterior."}
        self.configure_fake(findings=[finding])
        output = self.root / "revision"
        subprocess.run(self.cli + ["--from-preview", str(saved), "--invoke-model", "--output", str(output)],
                       check=True, capture_output=True)
        self.assertEqual(json.loads((output / "resultado.json").read_bytes())["respuesta"]["hallazgos"], [finding])
        self.assertFalse((self.bin / "gh.called").exists())

    def test_plan_reservas_then_edit_and_replay_after_pr_advances(self):
        base, head, manager, _ = self.java_reservas()
        request = "Comprueba si se puede reservar dos veces el mismo palco para la misma fecha"
        propose, prepare, proposal, preview = self.planning_commands(base, head, request)
        plan = {"archivos": [manager.name, "Reserva.java"], "criterios": [request], "pregunta": None}
        self.configure_fake(plan=plan)
        subprocess.run(propose + ["--invoke-planner"], check=True, capture_output=True)
        saved = json.loads(proposal.read_bytes())
        self.assertEqual(saved, {"version": 1, "plan": plan, "pull_request": {
            "url": "https://github.com/example/project/pull/7",
            "base_rama": base, "ancestro_comun": base, "candidato": head}})
        inputs = json.loads((self.root / "planificador.json").read_bytes())
        self.assertFalse(Path(inputs["cwd"]).is_relative_to(self.repo))
        self.assertEqual(inputs["ficheros"], ["respuesta.schema.json"])
        self.assertEqual(set(inputs["esquema"]["properties"]), {"pregunta", "criterios", "archivos"})
        instructions = inputs["prompt"].pop("instrucciones")
        self.assertNotIn("reservas.add", instructions)
        self.assertEqual(inputs["prompt"], {"peticion": request, "archivos": [
            {"ruta": manager.name, "estado": "modificado"}, {"ruta": "Reserva.java", "estado": "añadido"}]})
        calls = self.calls_read()
        self.assertEqual(sum("--output-last-message" in args for args in calls), 1)
        original = manager.read_text()
        manager.write_text("// Cambio posterior en la PR\n")
        advanced = self.commit()
        self.assertNotEqual(head, advanced)
        self.pr_cli(base, advanced)
        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')

        edited = "Comprueba que rechazar una reserva duplicada conserva la reserva original."
        saved["plan"]["criterios"] = [edited]
        proposal.write_bytes(review_diff.json_bytes(saved))
        subdir = self.repo / "src"
        subdir.mkdir()
        prepare[prepare.index("--repo") + 1] = str(subdir)
        subprocess.run(prepare, check=True, capture_output=True)
        view = json.loads(preview.read_bytes())
        self.assertEqual(view["pull_request"], saved["pull_request"])
        self.assertEqual(view["materiales"]["commit_candidato"], head)
        self.assertEqual(view["materiales"]["criterios"], [edited])
        self.assertEqual(view["materiales"]["archivos"][0]["candidato"]["texto"], original)
        result = subprocess.run(self.cli + ["--from-preview", str(preview)], check=True, capture_output=True)
        expected = {key: view[key] for key in ("estado", "materiales", "instrucciones", "esquema")}
        self.assertEqual(json.loads(result.stdout), expected)
        self.assertEqual(self.calls_read(), calls)
        self.assertFalse((self.bin / "gh.called").exists())

    def answer_command(self, source, answer, dest):
        return [*CLI, "plan-pr-review", "answer", "--repo", str(self.repo),
                "--from-proposal", str(source), "--answer", answer, "--save-proposal", str(dest), "--invoke-planner"]

    def test_save_proposal_rejects_linked_parents_before_external_calls(self):
        propose, _, question, _ = self.planning_commands(self.base, self.head, "Revisa el cálculo.")
        self.configure_fake(plan={"archivos": [], "criterios": [], "pregunta": "¿Qué valor?"})
        subprocess.run(propose + ["--invoke-planner"], check=True, capture_output=True)
        plan = {"archivos": ["app.py"], "criterios": ["Comprueba el contador."], "pregunta": None}
        self.configure_fake(plan=plan)
        physical = self.root / "fisico"
        (physical / "subdir").mkdir(parents=True)
        alias = self.root / "alias"
        alias.symlink_to(physical, target_is_directory=True)
        gh = self.bin / "gh"
        gh.write_text(gh.read_text().replace("#!/bin/sh\n", '#!/bin/sh\ntouch "$0.called"\n'))
        gh_called = self.bin / "gh.called"

        for action, relative in (("answer", Path("alias/plan.json")),
                                 ("propose", Path("alias/subdir/plan.json")),
                                 ("propose", Path("alias/../otro-plan.json"))):
            with self.subTest(action=action, destination=relative):
                command = (self.answer_command(question, "El contador.", relative) if action == "answer"
                           else [*propose[:-1], str(relative), "--invoke-planner"])
                calls = self.calls_read()
                result = subprocess.run(command, cwd=self.root, capture_output=True)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(self.calls_read(), calls)
                self.assertFalse(gh_called.exists())
                self.assertFalse(os.path.lexists(self.root / relative))
                self.assertFalse(os.path.lexists(physical / relative.relative_to("alias")))
                self.assertIn(str(alias), result.stderr.decode())
                self.assertIn("directorio físico", result.stderr.decode())

    def test_answer_physical_destination_reopens_and_preserves_occupied_names(self):
        propose, prepare, question, preview = self.planning_commands(self.base, self.head, "Revisa el cálculo.")
        self.configure_fake(plan={"archivos": [], "criterios": [], "pregunta": "¿Qué valor?"})
        subprocess.run(propose + ["--invoke-planner"], check=True, capture_output=True)
        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        plan = {"archivos": ["app.py"], "criterios": ["Comprueba el contador."], "pregunta": None}
        self.configure_fake(plan=plan)
        directory = self.root / "fisico"
        directory.mkdir()
        destination = directory / "plan.json"
        answer = self.answer_command(question, "El contador.", destination)
        destination.symlink_to("ausente.json")
        calls = self.calls_read()
        self.assertEqual(subprocess.run(answer, capture_output=True).returncode, 2)
        self.assertEqual(destination.readlink(), Path("ausente.json"))
        self.assertFalse((directory / "ausente.json").exists())
        self.assertEqual(self.calls_read(), calls)
        destination.unlink()
        subprocess.run(answer, check=True, capture_output=True)
        saved = destination.read_bytes()
        self.assertEqual(json.loads(saved)["plan"], plan)
        calls = self.calls_read()
        self.assertEqual(subprocess.run(answer, capture_output=True).returncode, 2)
        self.assertEqual(destination.read_bytes(), saved)
        prepare[prepare.index("--from-proposal") + 1] = str(destination)
        subprocess.run(prepare, check=True, capture_output=True)
        self.assertEqual(json.loads(preview.read_bytes())["materiales"]["criterios"], plan["criterios"])
        self.assertEqual(self.calls_read(), calls)
        self.assertFalse((self.bin / "gh.called").exists())

    def test_answer_selects_component_offline_against_inspected_commits(self):
        mail = self.repo / "correo.py"
        mail.write_text("límite = 1\n")
        ancestor = self.commit()
        original = "límite = 3\n"
        mail.write_text(original)
        (self.repo / "sms.py").write_text("límite = 2\n")
        head = self.commit()
        self.git(self.repo, "checkout", "-qb", "base-adelantada", ancestor)
        (self.repo / "solo_base.py").write_text("privado = True\n")
        branch_base = self.commit()
        request = "Comprueba que al reintentar un envío no se entreguen dos avisos."
        question = "¿El aviso llega por correo o por SMS?"
        reply = "Por correo, después de un fallo temporal."
        propose, _, source, preview = self.planning_commands(branch_base, head, request)
        self.configure_fake(plan={"archivos": [], "criterios": [], "pregunta": question})
        subprocess.run(propose + ["--invoke-planner"], check=True, capture_output=True)
        before = source.read_bytes()
        pinned = {"url": "https://github.com/example/project/pull/7", "base_rama": branch_base,
                  "ancestro_comun": ancestor, "candidato": head}
        self.assertEqual(json.loads(before)["pull_request"], pinned)
        self.git(self.repo, "checkout", "-q", "--detach", head)
        mail.write_text("límite = 8\n")
        (self.repo / "posterior.py").write_text("nuevo = True\n")
        self.pr_cli(branch_base, self.commit())
        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        selected = {"archivos": ["correo.py"], "criterios": ["Comprobar que el reintento no duplica el correo."],
                    "pregunta": None}
        self.configure_fake(plan=selected)
        destination = self.root / "aclarada.json"
        subprocess.run(self.answer_command(source, reply, destination), check=True, capture_output=True)
        received = json.loads((self.root / "planificador.json").read_bytes())
        self.assertEqual(received["ficheros"], ["respuesta.schema.json"])
        self.assertEqual(received["prompt"], {
            "instrucciones": plan_pr_review.ANSWER_INSTRUCTIONS, "peticion": request,
            "aclaraciones": [{"pregunta": question, "respuesta": reply}],
            "archivos": [{"ruta": "correo.py", "estado": "modificado"}, {"ruta": "sms.py", "estado": "añadido"}],
        })
        self.assertEqual(json.loads(destination.read_bytes()), {"version": 1, "pull_request": pinned, "plan": selected})
        subprocess.run([*CLI, "plan-pr-review", "preview", "--repo", str(self.repo),
                        "--from-proposal", str(destination), "--save-preview", str(preview)],
                       check=True, capture_output=True)
        view = json.loads(preview.read_bytes())
        self.assertEqual(view["pull_request"], pinned)
        materials = view["materiales"]
        self.assertEqual((materials["commit_base"], materials["commit_candidato"]), (ancestor, head))
        self.assertEqual(materials["criterios"], selected["criterios"])
        entry, = materials["archivos"]
        self.assertEqual((entry["archivo"], entry["base"]["texto"], entry["candidato"]["texto"]),
                         ("correo.py", "límite = 1\n", original))
        self.assertEqual(source.read_bytes(), before)
        self.assertEqual(sum("--output-last-message" in args for args in self.calls_read()), 2)
        self.assertFalse((self.bin / "gh.called").exists())

    def test_answer_v1_and_follow_up_keep_original_request_and_each_turn(self):
        source = self.root / "pregunta-v1.json"
        first, second = "¿Qué valor?", "¿Qué ocurre con cero?"
        pr = {"url": "https://github.com/example/project/pull/7", "base_rama": self.base,
              "ancestro_comun": self.base, "candidato": self.head}
        legacy = review_diff.json_bytes({"version": 1, "pull_request": pr,
                                         "plan": {"archivos": [], "criterios": [], "pregunta": first}})
        source.write_bytes(legacy)
        request, reply = "Comprueba los valores admitidos.", "El contador."
        following = self.root / "otra-pregunta.json"
        command = self.answer_command(source, reply, following)
        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        (self.bin / "gh").chmod(0o700)
        missing = subprocess.run(command, capture_output=True)
        self.assertEqual(missing.returncode, 2)
        self.assertIn(b"--request", missing.stderr)
        self.assertEqual(self.calls_read(), [])
        self.assertFalse(following.exists())
        self.configure_fake(plan={"archivos": [], "criterios": [], "pregunta": second})
        subprocess.run(command + ["--request", request], check=True, capture_output=True)
        first_turn = {"pregunta": first, "respuesta": reply}
        pending = following.read_bytes()
        doc = json.loads(pending)
        self.assertEqual((doc["version"], doc["pull_request"], doc["peticion"], doc["aclaraciones"],
                          doc["plan"]["pregunta"]), (2, pr, request, [first_turn], second))
        self.assertEqual(sum("--output-last-message" in args for args in self.calls_read()), 1)
        self.configure_fake(plan={"archivos": ["app.py"], "criterios": ["Aceptar el cero."], "pregunta": None})
        final = self.root / "plan.json"
        subprocess.run(self.answer_command(following, "Se admite.", final), check=True, capture_output=True)
        prompt = json.loads((self.root / "planificador.json").read_bytes())["prompt"]
        self.assertEqual(prompt["peticion"], request)
        self.assertEqual(prompt["aclaraciones"], [first_turn, {"pregunta": second, "respuesta": "Se admite."}])
        self.assertEqual(json.loads(final.read_bytes())["pull_request"], pr)
        self.assertEqual(source.read_bytes(), legacy)
        self.assertEqual(following.read_bytes(), pending)
        self.assertEqual(sum("--output-last-message" in args for args in self.calls_read()), 2)
        self.assertFalse((self.bin / "gh.called").exists())

    def test_answer_refusals_preserve_files_and_invocation_budget(self):
        self.pr_cli(self.base, self.head)
        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        src, dest = self.root / "pregunta.json", self.root / "destino.json"
        pending = {"version": 2, "peticion": "Revisa el cálculo.", "aclaraciones": [],
                   "pull_request": {"url": "https://github.com/example/project/pull/7", "base_rama": self.base,
                                    "ancestro_comun": self.base, "candidato": self.head},
                   "plan": {"archivos": [], "criterios": [], "pregunta": "¿Qué valor?"}}
        closed = {"archivos": ["app.py"], "criterios": ["Comprueba el contador."], "pregunta": None}
        for name, edits, reply, suffix, diagnostic in (
            ("sin autorización", {}, "El contador.", [], "--invoke-planner"),
            ("plan cerrado", {"plan": closed}, "El contador.", ["--invoke-planner"], "plan cerrado"),
            ("respuesta vacía", {}, "   ", ["--invoke-planner"], "--answer"),
            ("respuesta excesiva", {}, "x" * 16001, ["--invoke-planner"], "--answer"),
            ("otra petición", {}, "El contador.", ["--invoke-planner", "--request", "Otra"], "--request"),
            ("historial inválido", {"pull_request": dict(pending["pull_request"], ancestro_comun=self.head)},
             "El contador.", ["--invoke-planner"], "ancestro"),
            ("contexto inválido", {"aclaraciones": [{}]}, "El contador.", ["--invoke-planner"], "Aclaración"),
        ):
            with self.subTest(name):
                before = review_diff.json_bytes(dict(pending, **edits))
                src.write_bytes(before)
                cmd = self.answer_command(src, reply, dest)[:-1] + suffix
                result = subprocess.run(cmd, capture_output=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn(diagnostic, result.stderr.decode())
                self.assertEqual(src.read_bytes(), before)
                self.assertFalse(dest.exists())
                self.assertEqual(self.calls_read(), [])

        before = review_diff.json_bytes(pending)
        src.write_bytes(before)
        dest.write_bytes(b"ocupado")
        cmd = self.answer_command(src, "El contador.", dest)
        result = subprocess.run(cmd, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(dest.read_bytes(), b"ocupado")
        self.assertEqual(self.calls_read(), [])
        dest.unlink()
        self.configure_fake(plan=dict(closed, archivos=["inventado.py"]))
        invalid = subprocess.run(cmd, capture_output=True)
        self.assertEqual(invalid.returncode, 2)
        self.assertIn(b"inventado.py", invalid.stderr)
        self.assertEqual(src.read_bytes(), before)
        self.assertFalse(dest.exists())
        self.assertEqual(sum("--output-last-message" in args for args in self.calls_read()), 1)
        self.assertFalse((self.bin / "gh.called").exists())

    def test_planning_requires_authorization_and_eligible_changes(self):
        (self.repo / "notas.md").write_text("nota\n")
        (self.repo / "enlace.py").symlink_to("app.py")
        (self.repo / "grande.py").write_bytes(b"x" * (review_diff.MAX_FILE + 1))
        (self.repo / "app.py").chmod(0o755)
        head = self.commit()
        listing = subprocess.check_output(self.cli + ["--base", self.head, "--candidate", head,
                                                      "--list-files", "--reviewable-only"])
        self.assertEqual(json.loads(listing), {"base": self.head, "candidato": head, "archivos": []})
        propose, _, proposal, _ = self.planning_commands(self.head, head, "Revisa los cambios")
        gh = self.bin / "gh"
        gh.write_text(gh.read_text().replace("#!/bin/sh\n", '#!/bin/sh\ntouch "$0.called"\n'))
        result = subprocess.run(propose, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"--invoke-planner", result.stderr)
        self.assertFalse((self.bin / "gh.called").exists())
        result = subprocess.run(propose + ["--invoke-planner"], capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"no contiene archivos compatibles", result.stderr)
        self.assertTrue((self.bin / "gh.called").exists())
        self.assertEqual(self.calls_read(), [])
        self.assertFalse(proposal.exists())

    def test_local_plans_use_both_tips_and_keep_them_across_clarification(self):
        stock = self.repo / "stock.py"
        stock.write_text("stock += cantidad\n")
        ancestor = self.commit()
        self.git(self.repo, "checkout", "-qb", "base-stock")
        stock.write_text("stock += 1\n")
        base = self.commit()
        self.git(self.repo, "checkout", "-qb", "tema-stock", ancestor)
        (self.repo / "notas.txt").write_text("Cambio solo en la candidata\n")
        candidate = self.commit()
        self.assertEqual(self.git(self.repo, "merge-base", base, candidate).strip(), ancestor)
        gh = self.bin / "gh"
        gh.write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        gh.chmod(0o700)

        request = "Revisa si al cancelar un pedido se recupera el stock."
        criterion = "Al cancelar, devuelve todas las unidades del pedido."
        selected = {"archivos": ["stock.py"], "criterios": [criterion], "pregunta": None}
        question, answer = "¿Cuántas unidades se recuperan?", "Todas las unidades."
        pending = {"archivos": [], "criterios": [], "pregunta": question}
        pinned = {"base": base, "candidato": candidate}
        planner = [*CLI, "plan-pr-review"]
        repo = ["--repo", str(self.repo)]
        propose = planner + ["propose", *repo, "--base", "base-stock", "--candidate", "tema-stock",
                             "--request", request, "--invoke-planner", "--save-proposal"]
        prompt = {"instrucciones": plan_pr_review.INSTRUCTIONS, "peticion": request,
                  "archivos": [{"ruta": "stock.py", "estado": "modificado"}]}
        manual = self.cli + ["--base", base, "--candidate", candidate, "--file", "stock.py", "--criterion", criterion]
        inspected = subprocess.check_output(manual)
        manual_path = self.root / "manual.json"
        subprocess.run(manual + ["--save-preview", str(manual_path)], check=True, capture_output=True)

        for reply, name in ((selected, "directa"), (pending, "pregunta")):
            proposal = self.root / f"{name}.json"
            self.configure_fake(plan=reply)
            subprocess.run(propose + [str(proposal)], check=True, capture_output=True)
            self.assertEqual(json.loads((self.root / "planificador.json").read_bytes())["prompt"], prompt)
            self.assertEqual(json.loads(proposal.read_bytes())["diff_local"], pinned)
            if reply == pending:
                self.git(self.repo, "checkout", "--detach", "-q", ancestor)
                self.git(self.repo, "branch", "-f", "base-stock", candidate)
                self.git(self.repo, "branch", "-f", "tema-stock", ancestor)
                self.configure_fake(plan=selected)
                closed = self.root / "contestada.json"
                subprocess.run(self.answer_command(proposal, answer, closed), check=True, capture_output=True)
                received = json.loads((self.root / "planificador.json").read_bytes())
                self.assertEqual(received["prompt"], {**prompt, "instrucciones": plan_pr_review.ANSWER_INSTRUCTIONS,
                                                      "aclaraciones": [{"pregunta": question, "respuesta": answer}]})
                proposal = closed

            self.assertEqual(json.loads(proposal.read_bytes()), {"version": 1, "diff_local": pinned, "plan": selected})
            view = self.root / f"vista-{name}.json"
            subprocess.run(planner + ["preview", *repo, "--from-proposal", str(proposal), "--save-preview", str(view)],
                           check=True, capture_output=True)
            self.assertEqual(view.read_bytes(), manual_path.read_bytes())
            replay = subprocess.check_output(self.cli + ["--from-preview", str(view)])
            self.assertEqual(replay, inspected)
            materials = json.loads(replay)["materiales"]
            self.assertEqual((materials["commit_base"], materials["commit_candidato"], materials["criterios"]),
                             (base, candidate, [criterion]))
            entry, = materials["archivos"]
            self.assertEqual((entry["base"]["texto"], entry["candidato"]["texto"]), ("stock += 1\n", "stock += cantidad\n"))
        self.assertEqual(sum("--output-last-message" in args for args in self.calls_read()), 3)
        self.assertFalse((self.bin / "gh.called").exists())

    def test_merge_base_pins_manual_review_and_clarification_offline(self):
        self.git(self.repo, "branch", "candidata", self.head)
        self.git(self.repo, "checkout", "-qb", "base-local", self.base)
        (self.repo / "solo base.py").write_text("only_base = True\n")
        branch_base = self.commit()
        self.assertEqual(shutil.which(review_case.CODEX_EXECUTABLE), str(self.fake))
        offline = {**os.environ, "PATH": str(self.root)}
        pair = ["--base", "base-local", "--candidate", "candidata"]
        effective = {"base": branch_base, "candidato": self.head, "ancestro_comun": self.base}
        app = {"ruta": "app.py", "estado": "modificado"}
        listing = self.cli + pair + ["--list-files", "--reviewable-only"]
        self.assertEqual(json.loads(subprocess.check_output(listing, env=offline))["archivos"],
                         [app, {"ruta": "solo base.py", "estado": "eliminado"}])
        for options in (["--list-files"], ["--list-files", "--reviewable-only"]):
            self.assertEqual(json.loads(subprocess.check_output(
                self.cli + pair + options + ["--merge-base"], env=offline)), {**effective, "archivos": [app]})

        criterion = "Conservar el valor previo."
        manual = self.cli + pair + ["--merge-base", "--file", "app.py", "--criterion", criterion]
        manual_view, proposal, closed, view = (self.root / name for name in
                                               ("manual.json", "pregunta.json", "plan.json", "vista.json"))
        baseline = subprocess.check_output(manual, env=offline)
        subprocess.run(manual + ["--save-preview", str(manual_view)], env=offline, check=True)
        self.assertEqual(manual_view.read_bytes(), baseline)
        replay = self.cli + ["--from-preview", str(view)]
        self.configure_fake(plan={"archivos": [], "criterios": [], "pregunta": "¿Qué valor?"})
        planner = [*CLI, "plan-pr-review"]
        repo = ["--repo", str(self.repo)]
        subprocess.run(planner + ["propose", *repo, *pair, "--merge-base", "--request", "Comprueba el valor.",
                                  "--invoke-planner", "--save-proposal", str(proposal)], check=True)
        self.assertEqual(json.loads(proposal.read_bytes())["diff_local"], effective)
        self.assertEqual(json.loads((self.root / "planificador.json").read_bytes())["prompt"]["archivos"], [app])

        self.git(self.repo, "checkout", "--detach", "-q", self.base)
        self.git(self.repo, "branch", "-f", "base-local", self.head)
        self.git(self.repo, "branch", "-f", "candidata", branch_base)
        self.configure_fake(plan={"archivos": ["app.py"], "criterios": [criterion], "pregunta": None})
        answer = self.answer_command(proposal, "El valor anterior.", closed)
        subprocess.run(answer, check=True)
        self.assertEqual(json.loads(closed.read_bytes())["diff_local"], effective)
        self.assertEqual(json.loads((self.root / "planificador.json").read_bytes())["prompt"]["archivos"], [app])
        prepare = planner + ["preview", *repo, "--from-proposal", str(closed), "--save-preview", str(view)]
        subprocess.run(prepare, env=offline, check=True)
        self.assertEqual(view.read_bytes(), baseline)
        self.assertEqual(subprocess.check_output(replay, env=offline), baseline)
        selected = json.loads(baseline)["materiales"]
        self.assertEqual(selected["commit_base"], self.base)
        self.assertEqual(selected["archivos"][0]["base"]["texto"], "value = 1\n")

        calls = self.calls_read()
        self.assertEqual(sum("--output-last-message" in args for args in calls), 2)
        for path in (proposal, closed, view):
            document = json.loads(path.read_bytes())
            document["diff_local"]["ancestro_comun"] = branch_base
            path.write_bytes(review_diff.json_bytes(document))
        invalid_answer = self.root / "incorrecta.json"
        invalid_view = self.root / "incorrecta-vista.json"
        output = self.root / "revision"
        for command, destination in ((self.answer_command(proposal, "El valor anterior.", invalid_answer), invalid_answer),
                                     (prepare[:-1] + [str(invalid_view)], invalid_view),
                                     (replay + ["--invoke-model", "--output", str(output)], output)):
            result = subprocess.run(command, capture_output=True)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn(b"no coincide con el ancestro guardado", result.stderr)
            self.assertFalse(destination.exists())
        self.assertEqual(self.calls_read(), calls)

    def test_merge_base_rejects_missing_or_multiple_ancestors_before_outputs(self):
        def commit_with_parents(*parents):
            tree = self.git(self.repo, "rev-parse", f"{self.head}^{{tree}}").strip()
            args = [arg for parent in parents for arg in ("-p", parent)]
            return self.git(self.repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                            "-c", "commit.gpgsign=false", "commit-tree", tree, *args, "-m", "Ancestro de prueba").strip()

        other = commit_with_parents(self.base)
        left = commit_with_parents(self.head, other)
        right = commit_with_parents(other, self.head)
        independent = commit_with_parents()
        self.assertEqual(shutil.which(review_case.CODEX_EXECUTABLE), str(self.fake))
        proposal, view = self.root / "plan.json", self.root / "vista.json"
        for base, candidate, diagnostic in ((left, right, "varios ancestros comunes"),
                                            (self.head, independent, "no tienen ancestro común")):
            pair = ["--base", base, "--candidate", candidate, "--merge-base"]
            planner = [*CLI, "plan-pr-review", "propose",
                       "--repo", str(self.repo), *pair, "--request", "Revisa el cambio.",
                       "--invoke-planner", "--save-proposal", str(proposal)]
            review = self.cli + pair + ["--file", "app.py", "--criterion", "Revisa el cambio.",
                                        "--save-preview", str(view)]
            for command in (planner, review, self.cli + pair + ["--list-files"]):
                with self.subTest(diagnostic=diagnostic, command=command):
                    result = subprocess.run(command, capture_output=True)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn(diagnostic, result.stderr.decode())
                    self.assertEqual(result.stdout, b"")
                    self.assertFalse(proposal.exists())
                    self.assertFalse(view.exists())
                    self.assertFalse(list(self.root.glob(".vista-*")))
        self.assertEqual(self.calls_read(), [])

    def test_invalid_planning_sources_stop_before_external_calls(self):
        (self.repo / "notas.md").write_text("Sin cambios revisables\n")
        notes = self.commit()
        url = self.pr_cli(self.head, notes)[-1]
        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        proposal = self.root / "propuesta.json"
        command = [*CLI, "plan-pr-review", "propose", "--repo", str(self.repo),
                   "--request", "Comprueba el stock.", "--save-proposal", str(proposal)]
        for options, diagnostic in (
            ([], "--pr-url"), (["--base", self.base], "--candidate"), (["--candidate", self.head], "--base"),
            (["--pr-url", url, "--candidate", self.head], "--candidate"),
            (["--pr-url", url, "--base", self.base, "--candidate", self.head], "--pr-url"),
            (["--base", self.head, "--candidate", notes], "no contiene archivos compatibles"),
            (["--base", self.base, "--candidate", "0" * len(self.head)], "commit local disponible"),
        ):
            with self.subTest(options=options):
                result = subprocess.run(command + ["--invoke-planner", *options], capture_output=True)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(diagnostic, result.stderr.decode())
                self.assertFalse(proposal.exists())
        unauthorized = subprocess.run(command + ["--base", self.base, "--candidate", self.head], capture_output=True)
        self.assertEqual(unauthorized.returncode, 2)
        self.assertIn(b"--invoke-planner", unauthorized.stderr)
        self.assertFalse(proposal.exists())
        self.assertEqual(self.calls_read(), [])
        self.assertFalse((self.bin / "gh.called").exists())

    def test_local_proposal_requires_one_pinned_origin_and_a_changed_file(self):
        source, view = self.root / "propuesta.json", self.root / "vista.json"
        preview = [*CLI, "plan-pr-review", "preview", "--repo", str(self.repo),
                   "--from-proposal", str(source), "--save-preview", str(view)]
        local = {"base": self.base, "candidato": self.head}
        plan = {"archivos": ["app.py"], "criterios": ["Comprueba el valor."], "pregunta": None}
        pr = {"url": "https://github.com/example/project/pull/7", "base_rama": self.base,
              "ancestro_comun": self.base, "candidato": self.head}
        for origin, selection in (
            ({}, plan), ({"diff_local": local, "pull_request": pr}, plan),
            ({"diff_local": dict(local, base="main")}, plan),
            ({"diff_local": dict(local, candidato="0" * len(self.head))}, plan),
            ({"diff_local": local}, dict(plan, archivos=["inventado.py"])),
        ):
            with self.subTest(origin=origin, selection=selection):
                source.write_text(json.dumps({"version": 1, **origin, "plan": selection}))
                result = subprocess.run(preview, env={**os.environ, "PATH": str(self.root)}, capture_output=True)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertFalse(view.exists())
        self.assertEqual(self.calls_read(), [])

    def test_reviewable_listing_matches_planner_inventory_for_local_and_pr(self):
        self.git(self.repo, "checkout", "-qb", "base-revision")
        (self.repo / "base.hpp").write_text("int stock();\n")
        base = self.commit()
        self.git(self.repo, "checkout", "-qb", "tema", self.head)
        app = self.repo / "app.py"
        app.unlink()
        app.mkdir()
        for path in ("app.py/hijo.py", "uno.cpp", "dos.h", "Tres.java", "notas.md"):
            (self.repo / path).write_text("/* fixture */\n")
        (self.repo / "enlace.py").symlink_to("app.py/hijo.py")
        candidate = self.commit()

        gh = self.bin / "gh"
        gh.write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        gh.chmod(0o700)
        self.configure_fake(plan={"archivos": ["dos.h"], "criterios": ["Comprueba la cabecera."], "pregunta": None})
        for local in (True, False):
            with self.subTest(local=local):
                if local:
                    source = ["--base", "base-revision", "--candidate", "tema"]
                    full_source = ["--base", base, "--candidate", candidate]
                    metadata = {"base": base, "candidato": candidate}
                else:
                    url = self.pr_cli(base, candidate)[-1]
                    source = full_source = ["--pr-url", url]
                    metadata = {"url": url, "base_rama": base, "ancestro_comun": self.head, "candidato": candidate}

                expected = [("Tres.java", "añadido"), ("app.py/hijo.py", "añadido")]
                if local:
                    expected.append(("base.hpp", "eliminado"))
                expected.extend([("dos.h", "añadido"), ("uno.cpp", "añadido")])
                complete = sorted(expected + [("app.py", "eliminado"), ("enlace.py", "añadido"), ("notas.md", "añadido")])
                calls = self.calls_read()
                for args, pairs in ((full_source + ["--list-files"], complete),
                                    (source + ["--list-files", "--reviewable-only"], expected)):
                    listing = json.loads(subprocess.check_output(self.cli + args))
                    self.assertEqual(listing, {**metadata, "archivos": [{"ruta": p, "estado": s} for p, s in pairs]})
                self.assertEqual(self.calls_read(), calls)
                proposal = self.root / ("local.json" if local else "pr.json")
                subprocess.run([*CLI, "plan-pr-review", "propose",
                                "--repo", str(self.repo), *source, "--request", "Revisa las cabeceras.",
                                "--invoke-planner", "--save-proposal", str(proposal)], check=True, capture_output=True)
                received = json.loads((self.root / "planificador.json").read_bytes())
                self.assertEqual(received["prompt"]["archivos"], listing["archivos"])
                explained = json.loads(subprocess.check_output([
                    *CLI, "plan-pr-review", "inspect", "--repo", self.repo, "--from-proposal", proposal,
                    "--explain-exclusions"]))
                self.assertEqual([{"ruta": e["ruta"], "estado": e["estado"]}
                                  for e in explained["elegibles_por_metadatos"]], received["prompt"]["archivos"])
                self.assertEqual(explained["total_excluidas"], 3)
                self.assertEqual(explained["comparacion"]["tipo"], "puntas" if local else "pull_request")
                self.assertFalse((self.bin / "gh.called").exists())

    def test_inspect_scope_preserves_order_and_supports_pinned_origins(self):
        self.git(self.repo, "checkout", "-qb", "base-inspect", self.base)
        (self.repo / "solo-base.py").write_text("value = 4\n")
        branch_base = self.commit()
        self.git(self.repo, "checkout", "-qb", "candidata-inspect", self.head)
        for path in ("dos  espacios.py", "uno espacio.py", "omitida.py"):
            (self.repo / path).write_text("value = 3\n")
        (self.repo / "texto inválido.txt").write_text("No elegible.\n")
        # El inventario solo comprueba metadatos. La vista rechazaría este blob.
        (self.repo / "binario.py").write_bytes(b"\x00")
        candidate = self.commit()
        local = {"base": self.base, "candidato": candidate}
        merge_base = {**local, "base": branch_base, "ancestro_comun": self.base}
        pr = {"url": "https://github.com/example/project/pull/7", "base_rama": branch_base,
              "ancestro_comun": self.base, "candidato": candidate}
        criteria = ["  Comprobar el segundo criterio.  ", "Comprobar el primero."]
        plan = {"archivos": ["dos  espacios.py", "binario.py"], "criterios": criteria, "pregunta": None}
        source = self.root / "propuesta.json"
        inspect = [*CLI, "plan-pr-review", "inspect",
                   "--repo", str(self.repo), "--from-proposal", str(source)]
        env = {**os.environ, "PATH": str(self.root)}
        for origin, mode in (({"diff_local": local}, "puntas"), ({"diff_local": merge_base}, "ancestro_comun"),
                             ({"pull_request": pr}, "pull_request")):
            with self.subTest(mode=mode):
                source.write_bytes(review_diff.json_bytes({"version": 1, **origin, "plan": plan}))
                before = source.read_bytes()
                tree = snapshot_tree(self.repo)
                first = subprocess.check_output(inspect, env=env)
                self.assertEqual(subprocess.check_output(inspect, env=env), first)
                result = json.loads(first)
                self.assertEqual(result["estado"], "plan_cerrado")
                self.assertEqual(result["comparacion"],
                                 {"tipo": mode, "base_efectiva": self.base, "candidato": candidate})
                self.assertEqual(result["total_cambiadas"], 6)
                self.assertEqual(result["total_elegibles_por_metadatos"], 5)
                self.assertEqual(result["seleccionadas"],
                                 [{"ruta": name, "estado": "añadido"} for name in plan["archivos"]])
                self.assertEqual(result["fuera_de_seleccion"], [
                    {"ruta": "app.py", "estado": "modificado"},
                    {"ruta": "omitida.py", "estado": "añadido"},
                    {"ruta": "uno espacio.py", "estado": "añadido"},
                ])
                self.assertEqual(result["criterios"], criteria)
                self.assertEqual(source.read_bytes(), before)
                self.assertEqual(snapshot_tree(self.repo), tree)

        question = {"archivos": [], "criterios": [], "pregunta": "¿Qué valor priorizar?"}
        source.write_bytes(review_diff.json_bytes({"version": 2, "diff_local": merge_base, "plan": question,
                                                   "peticion": "Revisa los valores.", "aclaraciones": []}))
        pending = json.loads(subprocess.check_output(inspect, env=env))
        self.assertEqual(pending["pregunta"], question["pregunta"])
        expanded = json.loads(subprocess.check_output([*inspect, "--explain-exclusions"], env=env))
        self.assertEqual(expanded["pregunta"], question["pregunta"])
        for key in ("seleccionadas", "fuera_de_seleccion", "total_seleccionadas", "total_fuera_de_seleccion"):
            self.assertIsNone(expanded[key])
        self.assertEqual(expanded["total_excluidas"], 1)
        direct = json.loads(subprocess.check_output([
            *self.cli, "--base", branch_base, "--candidate", candidate, "--merge-base",
            "--list-files", "--explain-exclusions"]))
        for key in ("comparacion", "elegibles_por_metadatos", "excluidas"):
            self.assertEqual(direct[key], expanded[key])
        self.assertEqual(pending["estado"], "pregunta_pendiente")
        self.assertEqual(pending["elegibles_por_metadatos"], result["elegibles_por_metadatos"])
        self.assertIsNone(pending["seleccionadas"])
        self.assertIsNone(pending["fuera_de_seleccion"])

        source.write_bytes(review_diff.json_bytes({"version": 1, "diff_local": merge_base,
                                                   "plan": {**plan, "archivos": ["solo-base.py"]}}))
        invalid = subprocess.run(inspect, env=env, capture_output=True)
        self.assertEqual(invalid.returncode, 2)
        self.assertIn(b"Ruta fuera del diff revisable: solo-base.py", invalid.stderr)
        self.assertEqual(invalid.stdout, b"")
        self.assertEqual(self.calls_read(), [])

    def test_inspect_works_without_a_temporary_directory(self):
        # Un archivo regular impide crear cualquier hijo, también al ejecutar como root.
        blocked_temp = self.root / "no-es-directorio"
        blocked_temp.write_text("Sin temporales.")
        invalid_config = self.root / "config-invalida"
        invalid_config.write_text("[seccion sin cerrar\n")
        trace = self.root / "git.trace"
        launcher = (
            "import runpy, sys, tempfile; "
            "tempfile.tempdir = sys.argv.pop(1); "
            "runpy.run_module('code_review_orchestrator', run_name='__main__', alter_sys=True)"
        )
        proposal = self.root / "propuesta-sin-temporales.json"
        command = [sys.executable, "-B", "-c", launcher, str(blocked_temp),
                   "plan-pr-review", "inspect", "--repo", str(self.repo),
                   "--from-proposal", str(proposal)]
        environment = {**os.environ, "PATH": str(self.root),
                       "GIT_CONFIG_GLOBAL": str(invalid_config), "GIT_CONFIG_SYSTEM": str(invalid_config),
                       "GIT_TRACE": str(trace)}
        origin = {"diff_local": {"base": self.base, "candidato": self.head, "ancestro_comun": self.base}}
        selected = [{"ruta": "app.py", "estado": "modificado"}]
        criteria = ["  Conserva el valor.  ", "Mantén el orden."]
        for question in (None, "¿Qué valor priorizar?"):
            with self.subTest(question=question):
                closed = question is None
                plan = {"archivos": ["app.py"] if closed else [],
                        "criterios": criteria if closed else [], "pregunta": question}
                proposal.write_bytes(review_diff.json_bytes({"version": 1, **origin, "plan": plan}))
                inspected = subprocess.run(command, env=environment, capture_output=True)
                self.assertEqual(inspected.returncode, 0, inspected.stderr)
                result = json.loads(inspected.stdout)
                self.assertEqual(result["diff_local"], origin["diff_local"])
                self.assertEqual(result["estado"], "plan_cerrado" if closed else "pregunta_pendiente")
                self.assertEqual(result["elegibles_por_metadatos"], selected)
                self.assertEqual(result["seleccionadas"], selected if closed else None)
                self.assertEqual(result["fuera_de_seleccion"], [] if closed else None)
                self.assertEqual(result["criterios"], plan["criterios"])
                self.assertEqual(result["pregunta"], question)
                expanded = json.loads(subprocess.check_output([*command, "--explain-exclusions"], env=environment))
                self.assertEqual(expanded["excluidas"], [])
                self.assertEqual(expanded["total_fuera_de_seleccion"], 0 if closed else None)
        self.assertFalse(trace.exists())
        self.assertEqual(self.calls_read(), [])

    def test_planner_skips_file_replaced_by_directory_before_invocation(self):
        path = self.repo / "app.py"
        path.unlink()
        path.mkdir()
        (path / "notas.txt").write_text("Notas del cambio\n")
        candidate = self.commit()

        propose, _, proposal, _ = self.planning_commands(self.head, candidate, "Revisa app.py")
        self.configure_fake(plan={"archivos": ["app.py"], "criterios": ["Comprueba el cambio."], "pregunta": None})
        result = subprocess.run(propose + ["--invoke-planner"], capture_output=True)
        calls = sum("--output-last-message" in args for args in self.calls_read())
        self.assertEqual((calls, result.returncode, proposal.exists()), (0, 2, False))
        self.assertIn(b"no contiene archivos compatibles", result.stderr)
        self.assertEqual(self.calls_read(), [])

    def test_planner_checks_both_file_directory_transitions_and_their_children(self):
        legacy = self.repo / "legado.py"
        legacy.mkdir()
        (legacy / "viejo.py").write_text("anterior = 1\n")
        module = self.repo / "gestor.py"
        module.write_text("valor = 1\n")
        base = self.commit()
        (legacy / "viejo.py").unlink()
        legacy.rmdir()
        legacy.write_text("sustituto = 1\n")
        app = self.repo / "app.py"
        app.unlink()
        app.mkdir()
        (app / "nuevo.py").write_text("nuevo = 1\n")
        module.write_text("valor = 2\n")
        candidate = self.commit()

        full = [{"ruta": path, "estado": state} for path, state in (
            ("app.py", "eliminado"), ("app.py/nuevo.py", "añadido"), ("gestor.py", "modificado"),
            ("legado.py", "añadido"), ("legado.py/viejo.py", "eliminado"))]
        listing = subprocess.check_output(self.pr_cli(base, candidate) + ["--list-files"])
        self.assertEqual(json.loads(listing)["archivos"], full)
        eligible = [entry for entry in full if entry["ruta"] not in ("app.py", "legado.py")]
        selected = [entry["ruta"] for entry in eligible]
        self.configure_fake(plan={"archivos": selected, "criterios": ["Comprueba el cambio."], "pregunta": None})
        propose, prepare, _, preview = self.planning_commands(base, candidate, "Revisa los módulos")
        subprocess.run(propose + ["--invoke-planner"], check=True, capture_output=True)
        received = json.loads((self.root / "planificador.json").read_bytes())
        self.assertEqual(received["prompt"]["archivos"], eligible)
        subprocess.run(prepare, check=True, capture_output=True)
        entries = json.loads(preview.read_bytes())["materiales"]["archivos"]
        self.assertEqual([entry["archivo"] for entry in entries], selected)
        self.assertIsNone(entries[0]["base"])
        self.assertIsNone(entries[2]["candidato"])
        self.assertEqual(sum("--output-last-message" in args for args in self.calls_read()), 1)

    def test_pending_question_and_invented_path_do_not_create_a_preview(self):
        propose, prepare, proposal, preview = self.planning_commands(self.base, self.head, "Revísalo")
        question = {"pregunta": "¿Qué comportamiento de la aplicación quieres revisar?", "archivos": [], "criterios": []}
        self.configure_fake(plan=question)
        subprocess.run(propose + ["--invoke-planner"], check=True, capture_output=True)
        saved = json.loads(proposal.read_bytes())
        self.assertEqual(saved["plan"], question)
        result = subprocess.run(prepare, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"Pregunta pendiente", result.stderr)
        self.assertFalse(preview.exists())
        self.assertEqual(sum("--output-last-message" in args for args in self.calls_read()), 1)
        proposal.unlink()
        self.configure_fake(plan={"pregunta": None, "archivos": ["inventado.py"], "criterios": ["Comprobar el valor"]})
        result = subprocess.run(propose + ["--invoke-planner"], capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"inventado.py", result.stderr)
        self.assertFalse(proposal.exists())
        self.assertEqual(sum("--output-last-message" in args for args in self.calls_read()), 2)

    def test_edited_proposal_checks_shape_scope_and_objects_before_writing(self):
        propose, prepare, proposal, preview = self.planning_commands(self.base, self.head, "Comprueba el valor")
        self.configure_fake(plan={"pregunta": None, "archivos": ["app.py"], "criterios": ["Comprueba el valor"]})
        subprocess.run(propose + ["--invoke-planner"], check=True, capture_output=True)
        saved = json.loads(proposal.read_bytes())
        calls = self.calls_read()
        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        for field, key, invalid, diagnostic in (
            ("plan", "archivos", ["inventado.py"], "Fuera del diff"),
            ("plan", "archivos", ["app.py"] * 4, "1 a 3"),
            ("plan", "archivos", ["../app.py"], "rutas relativas"),
            ("plan", "criterios", ["x"] * 6, "1 y 5"),
            ("plan", "criterios", [17], "listas de texto"),
            ("plan", "invoke_model", True, "debe contener"),
            ("pull_request", "ancestro_comun", self.head, "ancestro común"),
            ("pull_request", "candidato", "a" * 40, "objetos Git"),
        ):
            with self.subTest(field=key, valor=invalid):
                changed = copy.deepcopy(saved)
                changed[field][key] = invalid
                proposal.write_bytes(review_diff.json_bytes(changed))
                result = subprocess.run(prepare, capture_output=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn(diagnostic, result.stderr.decode())
                self.assertFalse(preview.exists())
        proposal.write_bytes(review_diff.json_bytes(saved))
        preview.write_bytes(b"destino ocupado")
        self.assertEqual(subprocess.run(prepare, capture_output=True).returncode, 2)
        self.assertEqual(preview.read_bytes(), b"destino ocupado")
        self.assertEqual(subprocess.run(propose + ["--invoke-planner"], capture_output=True).returncode, 2)
        self.assertEqual(json.loads(proposal.read_bytes()), saved)
        self.assertFalse((self.bin / "gh.called").exists())
        self.assertEqual(self.calls_read(), calls)

    def test_mixed_cpp_python_diff_checks_deleted_header_citations(self):
        header = self.repo / "valor.hpp"
        header.write_text("int valor();\n")
        base = self.commit()
        header.unlink()
        (self.repo / "valor.cpp").write_text("int valor() { return 7; }\n")
        (self.repo / "api.h").write_text("int valor();\n")
        (self.repo / "app.py").write_text("value = 7\n")
        head = self.commit()
        criterion = ["--criterion", "Comprobar el valor"]
        pr_header = self.pr_cli(base, head) + ["--file", "api.h", *criterion]
        preview = json.loads(subprocess.run(pr_header, check=True, capture_output=True).stdout)
        self.assertTrue(preview["instrucciones"].startswith("Revisa un cambio de C++ ya escrito."))

        command = self.cli + ["--base", base, "--candidate", head, "--file", "valor.cpp",
                              "--file", "app.py", "--file", header.name, *criterion]
        preview = json.loads(subprocess.run(command, check=True, capture_output=True).stdout)
        self.assertTrue(preview["instrucciones"].startswith("Revisa un cambio de C++ y Python ya escrito."))
        added, modified, deleted = preview["materiales"]["archivos"]
        self.assertIsNone(added["base"])
        self.assertEqual(modified["candidato"]["texto"], "value = 7\n")
        self.assertEqual(deleted["base"]["texto"], "int valor();\n")
        self.assertIsNone(deleted["candidato"])

        for side, expected_code in (("base", 0), ("candidato", 1)):
            with self.subTest(side=side):
                finding = {"archivo": header.name, "lado": side, "linea": 1, "evidencia": "int valor();",
                           "impacto": "Se elimina la declaración.", "comprobacion": "Revisar sus usos."}
                self.configure_fake(findings=[finding])
                output = self.root / side
                result = subprocess.run(command + ["--invoke-model", "--output", str(output)], capture_output=True)
                self.assertEqual(result.returncode, expected_code, result.stderr)
                report = json.loads((output / "resultado.json").read_bytes())
                if side == "base":
                    self.assertEqual(report["respuesta"]["hallazgos"], [finding])
                else:
                    self.assertIsNone(report["respuesta"])
                    self.assertIn("valor.hpp no existe en el lado candidato", report["detalle"])

    def test_mixed_python_pr_replays_offline_and_reviews_only_present_sides(self):
        retired = self.repo / "retirado.py"
        retired.write_bytes(b"old = 1\n")
        ancestor = self.commit()
        retired.unlink()
        (self.repo / "nuevo.py").write_bytes(b"new = 2\n")
        (self.repo / "app.py").write_bytes(b"value = 3\n")
        candidate = self.commit()
        self.git(self.repo, "checkout", "-qb", "advanced", ancestor)
        (self.repo / "nuevo.py").write_bytes(b"only_on_base_branch = True\n")
        advanced = self.commit()

        path = self.root / "preview.json"
        command = self.pr_command(advanced, candidate) + ["--file", "nuevo.py", "--file", "retirado.py"]
        subprocess.run(command + ["--save-preview", str(path)], check=True, capture_output=True)
        saved = json.loads(path.read_bytes())
        self.assertEqual(saved["materiales"]["commit_base"], ancestor)
        modified, added, deleted = saved["materiales"]["archivos"]
        self.assertEqual(modified["base"]["texto"], "value = 2\n")
        self.assertEqual(modified["candidato"]["texto"], "value = 3\n")
        self.assertIsNone(added["base"])
        self.assertIsNone(deleted["candidato"])
        self.assertEqual(added["diff"], "--- /dev/null\n+++ b/nuevo.py\n@@ -0,0 +1 @@\n+new = 2")
        self.assertEqual(deleted["diff"], "--- a/retirado.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-old = 1")
        for entry, side, commit, text in ((added, "candidato", candidate, "new = 2\n"),
                                          (deleted, "base", ancestor, "old = 1\n")):
            blob = self.git(self.repo, "rev-parse", f"{commit}:{entry['archivo']}").strip()
            self.assertEqual(entry[side], {"blob": blob, "sha256": digest(text.encode()), "texto": text})

        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        replay = self.cli + ["--from-preview", str(path)]
        for args in (saved["comando_vista_previa"], replay):
            preview = json.loads(subprocess.run(args, check=True, capture_output=True).stdout)
            for key in ("materiales", "instrucciones", "esquema"):
                self.assertEqual(preview[key], saved[key])
        self.assertEqual(self.calls_read(), [])

        findings = [{"archivo": name, "lado": side, "linea": 1, "evidencia": quote,
                     "impacto": "Cambia el valor exportado.", "comprobacion": "Comparar los módulos."}
                    for name, side, quote in (("nuevo.py", "candidato", "new = 2"),
                                              ("retirado.py", "base", "old = 1"))]
        self.configure_fake(findings=findings)
        output = self.root / "informe"
        subprocess.run(replay + ["--invoke-model", "--output", str(output)], check=True, capture_output=True)
        result = json.loads((output / "resultado.json").read_bytes())
        self.assertEqual(result["estado"], "informe_disponible")
        self.assertEqual(result["respuesta"]["hallazgos"], findings)
        self.assertFalse((self.bin / "gh.called").exists())
        for finding, wrong_side in zip(findings, ("base", "candidato")):
            with self.subTest(finding=finding), self.assertRaisesRegex(ValueError, "no existe en el lado"):
                response = dict(result["respuesta"], hallazgos=[dict(finding, lado=wrong_side)])
                review_diff.validate_response(review_diff.json_bytes(response), saved["materiales"])

    def test_save_preview_matches_stdout_and_replays_offline(self):
        command = self.pr_command(self.base, self.head, select_reviewer=True)
        expected = subprocess.run(command, check=True, capture_output=True).stdout
        path = self.root / "vista PR.json"
        result = subprocess.run(command + ["--save-preview", str(path)], check=True, capture_output=True)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(path.read_bytes(), expected)

        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        result = subprocess.run(self.cli + ["--from-preview", str(path)], check=True, capture_output=True)
        saved, replay = json.loads(expected), json.loads(result.stdout)
        for key in ("estado", "materiales", "instrucciones", "esquema", "seleccion_revisor"):
            self.assertEqual(replay[key], saved[key])
        self.assertFalse((self.bin / "gh.called").exists())
        self.assertEqual(self.calls_read(), [])

    def test_local_preview_pins_diverged_branches_and_reviews_inspected_materials(self):
        self.git(self.repo, "branch", "candidata", self.head)
        self.git(self.repo, "checkout", "-qb", "base-local", self.base)
        (self.repo / "app.py").write_text("value = 19\n")
        base = self.commit()
        self.assertEqual(self.git(self.repo, "merge-base", base, self.head).strip(), self.base)
        criterion = "Conservar el orden de los resultados."
        path = self.root / "vista-local.json"
        selection = ["--file", "app.py", "--criterion", criterion, "--model", SELECTED["model"],
                     "--provider", SELECTED["provider"], "--reasoning-effort", SELECTED["reasoning_effort"]]
        save = self.cli + ["--base", "base-local", "--candidate", "candidata", *selection, "--save-preview", str(path)]
        replay = self.cli + ["--from-preview", str(path)]
        # La inspección solo tiene Git. El simulador se habilita después para la invocación explícita.
        offline = {**os.environ, "PATH": str(self.root)}
        result = subprocess.run(save, env=offline, check=True, capture_output=True)
        self.assertEqual(result.stdout, b"")
        saved = json.loads(path.read_bytes())
        self.assertEqual(saved.pop("diff_local"), {"base": base, "candidato": self.head,
                                                  "archivos": ["app.py"], "criterios": [criterion]})
        original = subprocess.check_output(self.cli + ["--base", base, "--candidate", self.head, *selection], env=offline)
        self.assertEqual(saved, json.loads(original))

        self.git(self.repo, "branch", "-f", "candidata", base)
        inspected = subprocess.check_output(replay, env=offline)
        self.assertEqual(inspected, original)
        materials = saved["materiales"]
        self.assertEqual((materials["commit_base"], materials["commit_candidato"], materials["criterios"]),
                         (base, self.head, [criterion]))
        entry, = materials["archivos"]
        self.assertEqual((entry["base"]["texto"], entry["candidato"]["texto"]), ("value = 19\n", "value = 2\n"))
        self.assertEqual(self.calls_read(), [])

        self.configure_fake(capture_inputs=True)
        output = self.root / "revision"
        subprocess.run(replay + ["--invoke-model", "--output", str(output)], check=True, capture_output=True)
        received = json.loads((self.root / "recibido.json").read_bytes())
        self.assertEqual(received, {key: saved[key] for key in ("materiales", "instrucciones", "esquema")})
        self.assertEqual(configuration.sent_options(["codex", *self.calls_read()[-1]]),
                         review_case.codex_model_options(**SELECTED))

    def test_local_preview_rejects_occupied_target_tampering_and_missing_blob(self):
        path = self.root / "vista.json"
        save = self.review_command() + ["--save-preview", str(path)]
        subprocess.run(save, check=True, capture_output=True)
        original = path.read_bytes()
        occupied = subprocess.run(save + ["--criterion", "Otro criterio"], capture_output=True)
        self.assertEqual(occupied.returncode, 2, occupied.stderr)
        self.assertIn(b"ya existe", occupied.stderr)
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(list(self.root.glob(".vista-*")))

        output = self.root / "revision"
        review = self.cli + ["--from-preview", str(path), "--invoke-model", "--output", str(output)]
        for field in ("materiales", "criterios", "instrucciones", "esquema", "diff_local", "pull_request"):
            with self.subTest(field=field):
                altered = json.loads(original)
                if field == "materiales":
                    altered[field]["archivos"][0]["base"]["texto"] = "value = 99\n"
                elif field == "criterios":
                    altered["materiales"][field] = ["Cambiar el alcance."]
                else:
                    altered[field] = {}
                path.write_bytes(review_diff.json_bytes(altered))
                result = subprocess.run(review, capture_output=True)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("selección" if field == "criterios" else field, result.stderr.decode())
                self.assertFalse(output.exists())
        path.write_bytes(original)
        blob = self.git(self.repo, "rev-parse", f"{self.head}:app.py").strip()
        (self.repo / ".git" / "objects" / blob[:2] / blob[2:]).unlink()
        result = subprocess.run(review, capture_output=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(blob.encode(), result.stderr)
        self.assertFalse(output.exists())
        self.assertEqual(self.calls_read(), [])

    def test_save_preview_preserves_existing_file_and_dangling_symlink(self):
        command = self.pr_command(self.base, self.head)
        path = self.root / "vista.json"
        subprocess.run(command + ["--save-preview", str(path)], check=True, capture_output=True)
        original = path.read_bytes()
        dangling = self.root / "enlace"
        dangling.symlink_to(self.root / "ausente")
        for target in (path, dangling):
            with self.subTest(target=target.name):
                result = subprocess.run(command + ["--criterion", "Otro criterio", "--save-preview", str(target)],
                                        capture_output=True)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(b"ya existe", result.stderr)
                self.assertEqual(result.stdout, b"")
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(dangling.readlink(), self.root / "ausente")
        self.assertFalse(dangling.exists())

    def test_save_preview_two_cli_writers_publish_only_the_winner(self):
        command = self.pr_command(self.base, self.head)
        path = self.root / "compartida.json"
        criteria = ["Primero", "Segundo"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            writers = [pool.submit(subprocess.run, command + ["--criterion", criterion, "--save-preview", str(path)],
                                   capture_output=True, timeout=15) for criterion in criteria]
            results = [writer.result() for writer in writers]
        codes = [result.returncode for result in results]
        self.assertCountEqual(codes, [0, 2])
        self.assertTrue(all(result.stdout == b"" for result in results))
        winner = command + ["--criterion", criteria[codes.index(0)]]
        self.assertEqual(path.read_bytes(), subprocess.run(winner, check=True, capture_output=True).stdout)

    def test_save_preview_preserves_destination_created_at_publication(self):
        args = self.pr_command(self.base, self.head)[len(CLI) + 1:]
        expected = subprocess.run([*CLI, "review-diff", *args],
                                  check=True, capture_output=True).stdout
        directory = self.root / "salida"
        directory.mkdir()
        target = directory / "vista.json"
        foreign = directory / ".vista-ajena"
        foreign.write_bytes(b"temporal ajeno")
        winner = b"vista del otro escritor\n"

        def publish(operation, staged, destination):
            self.assertEqual(destination, target)
            self.assertEqual(Path(staged).parent, directory)
            self.assertEqual(Path(staged).read_bytes(), expected)
            with target.open("xb") as writer:
                writer.write(winner)
            return operation(staged, destination)

        stderr = io.StringIO()
        with patch.object(review_diff, "os", wraps=os) as filesystem, redirect_stderr(stderr):
            # El escritor llega en el mismo punto con publicación exclusiva o con reemplazo.
            filesystem.link.side_effect = partial(publish, os.link)
            filesystem.replace.side_effect = partial(publish, os.replace)
            code = review_diff.main([*args, "--save-preview", str(target)])

        self.assertEqual(filesystem.link.call_count + filesystem.replace.call_count, 1)
        with self.subTest(contrato="código de salida"):
            self.assertEqual(code, 2, stderr.getvalue())
        with self.subTest(contrato="contenido del ganador"):
            self.assertEqual(target.read_bytes(), winner)
        self.assertEqual(set(directory.iterdir()), {target, foreign})
        self.assertEqual(foreign.read_bytes(), b"temporal ajeno")
        self.assertEqual(self.calls_read(), [])

    def test_save_preview_generation_and_write_failures_leave_no_output(self):
        directory = self.root / "salida"
        directory.mkdir()
        save = ["--save-preview", str(directory / "vista.json")]
        missing = self.pr_command(self.base, "a" * 40)
        result = subprocess.run(missing + save, capture_output=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b"a" * 40, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(list(directory.iterdir()), [])

        def limit_file_size():
            resource.setrlimit(resource.RLIMIT_FSIZE, (128, 128))

        command = self.pr_command(self.base, self.head)
        result = subprocess.run(command + save, preexec_fn=limit_file_size, capture_output=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(os.strerror(errno.EFBIG).encode(), result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(list(directory.iterdir()), [])

    def test_save_preview_rejects_other_modes_and_review_options_before_gh(self):
        self.pr_command(self.base, self.head)
        (self.bin / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        path = self.root / "vista.json"
        args = self.cli + ["--file", "app.py", "--criterion", "Comprobar", "--save-preview", str(path)]
        pr = ["--pr-url", "https://github.com/example/project/pull/7"]
        output = self.root / "registro"
        local = ["--base", self.base, "--candidate", self.head]
        for options in (local + ["--invoke-model", "--output", str(output)], local + ["--list-files"],
                        ["--snapshot", self.head], ["--from-preview", str(path)],
                        pr + ["--invoke-model"], pr + ["--output", str(output)],
                        pr + ["--invoke-model", "--output", str(output)], pr + ["--candidate", self.head]):
            with self.subTest(options=options):
                result = subprocess.run(args + options, capture_output=True)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, b"")
        self.assertFalse(path.exists())
        self.assertFalse(output.exists())
        self.assertFalse((self.bin / "gh.called").exists())
        self.assertEqual(self.calls_read(), [])

    def test_from_preview_rejects_misleading_merge_base_and_shallow_history(self):
        shallow = self.root / "shallow"
        candidate = shallow_pr_clone(self.repo, self.base, self.head, shallow)
        self.assertEqual(self.git(self.repo, "diff", self.head, candidate, "--", "app.py"), "")
        self.assertEqual(self.git(shallow, "merge-base", self.head, candidate).strip(), self.base)
        saved, _ = self.pr_preview(self.base, candidate)
        preview = self.root / "preview.json"
        preview.write_text(json.dumps(saved))
        command = [*CLI, "review-diff", "--from-preview", str(preview)]
        with self.subTest(vista="válida", repo=shallow.name):
            inspected = subprocess.run(command + ["--repo", str(shallow)], capture_output=True, timeout=15)
            self.assertEqual(inspected.returncode, 2, inspected.stderr)
            self.assertEqual(inspected.stdout, b"")
            self.assertIn(b"superficial", inspected.stderr)
            self.assertEqual(self.calls_read(), [])

        saved["pull_request"]["base_rama"] = self.head
        preview.write_text(json.dumps(saved))
        for repo, diagnostic in ((self.repo, "ancestro común"), (shallow, "superficial")):
            with self.subTest(repo=repo.name):
                output = self.root / f"registro-{repo.name}"
                result = subprocess.run(command + ["--repo", str(repo), "--invoke-model", "--output", str(output)],
                                        capture_output=True, timeout=15)
                self.assertEqual((result.returncode, output.exists(), self.calls_read()), (2, False, []), result.stderr)
                self.assertIn(diagnostic, result.stderr.decode())

        self.assertFalse((self.bin / "gh.called").exists())
        self.assertFalse((shallow / ".git" / "FETCH_HEAD").exists())

    def test_from_preview_rebuilds_and_reviews_offline_using_saved_selection(self):
        saved, command = self.saved_pr(select_reviewer=True)
        saved["comando_vista_previa"] = [str(self.bin / "gh"), "--invoke-model"]
        (self.root / "preview.json").write_text(json.dumps(saved))
        repeated = json.loads(subprocess.run(command, check=True, capture_output=True).stdout)
        for key in ("materiales", "instrucciones", "esquema", "seleccion_revisor"):
            self.assertEqual(repeated[key], saved[key])
        self.assertEqual(self.calls_read(), [])

        output = self.root / "registro nuevo"
        invoke = command + ["--invoke-model", "--output", str(output)]
        subprocess.run(invoke, check=True, capture_output=True)
        self.assertEqual(evaluation.read_json(output / "materiales.json"), saved["materiales"])
        self.assertEqual(evaluation.read_json(output / "respuesta.schema.json"), saved["esquema"])
        self.assertEqual((output / "instrucciones.txt").read_text(), saved["instrucciones"])
        result = evaluation.read_json(output / "resultado.json")
        self.assertEqual(result["estado"], "informe_disponible")
        self.assertEqual(result["configuracion_revisor"]["argumentos_cli"], review_case.codex_model_options(**SELECTED))
        calls = self.calls_read()
        self.assertEqual(len(calls), 3)
        self.assertEqual(subprocess.run(invoke, capture_output=True).returncode, 2)
        self.assertEqual(self.calls_read(), calls)
        self.assertFalse((self.bin / "gh.called").exists())

    def test_from_preview_rejects_mismatches_and_missing_objects_before_invoking(self):
        saved, command = self.saved_pr()
        output = self.root / "run"
        cases = [
            ("materiales", "pruebas_ejecutadas", 0, "materiales"),
            ("materiales", "commit_candidato", self.base, "materiales"),
            ("esquema", "required", [], "esquema"),
            ("pull_request", "ancestro_comun", self.head, "ancestro común"),
            ("pull_request", "candidato", "a" * 40, "a" * 40),
            (None, "instrucciones", "Otras instrucciones", "instrucciones"),
            (None, "seleccion_revisor", {}, "selección congelada"),
        ]
        for section, key, value, diagnostic in cases:
            with self.subTest(key=key):
                altered = copy.deepcopy(saved)
                (altered if section is None else altered[section])[key] = value
                (self.root / "preview.json").write_text(json.dumps(altered))
                result = subprocess.run(command + ["--invoke-model", "--output", str(output)], capture_output=True)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(diagnostic, result.stderr.decode())
                self.assertFalse(output.exists())
                self.assertEqual(self.calls_read(), [])
        self.assertFalse((self.bin / "gh.called").exists())

    def test_from_preview_requires_repo_and_explicit_invocation_without_overrides(self):
        saved, command = self.saved_pr()
        (self.root / "preview.json").write_text(json.dumps(saved))
        output = self.root / "run"
        for options in (["--invoke-model"], ["--output", str(output)], ["--candidate", self.head],
                        ["--file", "app.py"], ["--criterion", "Otro"], ["--model", "otro"]):
            with self.subTest(options=options):
                self.assertEqual(subprocess.run(command + options, capture_output=True).returncode, 2)
        without_repo = [*CLI, "review-diff",
                        "--from-preview", str(self.root / "preview.json")]
        rejected = subprocess.run(without_repo, cwd=self.repo, capture_output=True)
        self.assertEqual(rejected.returncode, 2)
        self.assertIn(b"--repo", rejected.stderr)
        self.assertFalse(output.exists())
        self.assertEqual(self.calls_read(), [])

    def test_review_cli_transmits_all_options_through_preflights_and_execution(self):
        output = self.root / "review"
        subprocess.run(self.review_command(output, SELECTED), check=True, capture_output=True, timeout=15)
        calls = self.calls_read()
        self.assertEqual(calls[:2], [["--version"], ["exec", "--help"]])
        self.assertEqual(len(calls), 3)
        self.assertEqual(configuration.sent_options(["codex", *calls[-1]]), review_case.codex_model_options(**SELECTED))
        result = evaluation.read_json(output / "resultado.json")
        trace = result["configuracion_revisor"]
        self.assertEqual(trace["solicitada"], {"modelo": "fixture-model", "proveedor": "fixture_provider", "esfuerzo": "high"})
        self.assertEqual(trace["argumentos_cli"], review_case.codex_model_options(**SELECTED))
        for field in ("modelo", "proveedor", "esfuerzo"):
            self.assertEqual(trace["efectiva"][field], "no consta")
        self.assertEqual(trace["efectiva"]["procedencia"], [])
        self.assertNotIn("PRIVATE", json.dumps(trace))
        raw = evaluation.read_json(output / "revisor/resultado.json")
        self.assertEqual(raw["comando"], result["revisor"]["comando"])
        self.assertEqual(raw["limite_segundos"], 180)

    def test_prepare_cli_freezes_and_run_sends_same_selection_to_eight_calls(self):
        experiment = self.root / "cli-campaign"
        command = [sys.executable, "-B", str(self.source / "evaluate_review_diff.py"), "prepare",
                   "--output", str(experiment), "--model", "fixture-model", "--provider", "fixture_provider",
                   "--reasoning-effort", "high"]
        subprocess.run(command, check=True, capture_output=True, timeout=15)
        self.assertEqual(self.calls_read(), [])
        manifest, _ = evaluation.validate_preparation(experiment)
        self.assertEqual(manifest["version"], 2)
        self.assertIn("configuracion-revisor.json", manifest["sha256"])
        self.assertEqual(evaluation.frozen_selection(experiment, manifest), SELECTED)
        command = [sys.executable, "-B", str(self.source / "evaluate_review_diff.py"), "run",
                   "--experiment", str(experiment), "--invoke-model"]
        subprocess.run(command, check=True, capture_output=True, timeout=30)
        calls = self.calls_read()
        self.assertEqual(len(calls), 24)
        for index in range(0, len(calls), 3):
            self.assertEqual(calls[index:index+2], [["--version"], ["exec", "--help"]])
            self.assertEqual(configuration.sent_options(["codex", *calls[index+2]]),
                             review_case.codex_model_options(**SELECTED))
        _, entries = evaluation.archives(experiment)
        self.assertTrue(all(state == "informe_disponible" for _, state, _, _ in entries))
        with self.assertRaises(FileExistsError):
            self.run_campaign(experiment)
        self.assertEqual(len(self.calls_read()), 24)

    def test_omitted_options_preserve_preview_and_command_without_reading_config(self):
        self.events.write_text("[]")
        with patch.object(review_case.Path, "open", side_effect=AssertionError("No leer configuración")):
            review_case.validate_codex_provider(None)
            review_case.validate_codex_provider("openai")
        preview = subprocess.run(self.review_command(), check=True, capture_output=True, timeout=15)
        self.assertNotIn("seleccion_revisor", json.loads(preview.stdout))
        output = self.root / "default-review"
        subprocess.run(self.review_command(output), check=True, capture_output=True, timeout=15)
        self.assertEqual(configuration.sent_options(["codex", *self.calls_read()[-1]]), [])
        result = evaluation.read_json(output / "resultado.json")
        self.assertEqual(result["configuracion_revisor"]["argumentos_cli"], [])
        self.assertEqual(result["configuracion_revisor"]["solicitada"]["modelo"], "no fijado por el lanzador")

    def test_review_cli_normalizes_output_parent_before_passing_last_message(self):
        parent = self.root / "parent"
        nested = parent / "nested"
        nested.mkdir(parents=True)
        (self.root / "alias").symlink_to(nested, target_is_directory=True)

        subprocess.run(self.review_command(Path("alias/../review")), cwd=self.root,
                       check=True, capture_output=True, timeout=15)

        command = self.calls_read()[-1]
        expected = parent.resolve() / "review"
        self.assertEqual(command[command.index("--output-last-message") + 1],
                         str(expected / "revisor/respuesta_original.json"))
        self.assertTrue((expected / "resultado.json").is_file())
        self.assertFalse((self.root / "review").exists())

    def test_review_cli_preserves_existing_output_and_dangling_symlink(self):
        (self.root / "nested").mkdir()
        existing = self.root / "existing"
        existing.mkdir()
        original = existing / "resultado.json"
        original.write_bytes(b"registro conservado\n")
        dangling = self.root / "dangling"
        missing = self.root / "missing"
        dangling.symlink_to(missing)

        for destination in (existing, dangling):
            with self.subTest(destination=destination.name):
                output = Path("nested") / ".." / destination.name
                result = subprocess.run(self.review_command(output), cwd=self.root,
                                        capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 2, result.stderr)

        self.assertEqual(set(existing.iterdir()), {original})
        self.assertEqual(original.read_bytes(), b"registro conservado\n")
        self.assertEqual(dangling.readlink(), missing)
        self.assertFalse(missing.exists())
        self.assertEqual(self.calls_read(), [])

    def test_invalid_api_selections_fail_before_outputs_preflights_or_reservations(self):
        invalid = ({"model": ""}, {"model": "--flag"}, {"model": "\ud800"},
                   {"reasoning_effort": []}, {"reasoning_effort": "High"},
                   {"provider": "https://example.invalid"}, {"provider": "model_providers.x"},
                   {"provider": 'x";approval_policy="always'}, {"provider": "missing_provider"})
        for index, options in enumerate(invalid):
            with self.subTest(options=repr(options)), patch.object(review_case, "run_process") as process:
                output = self.root / f"invalid-{index}"
                with self.assertRaises(ValueError):
                    review_diff.run_review({"archivos": [{"archivo": "app.py"}]}, output, **options)
                self.assertFalse(output.exists())
                with self.assertRaises(ValueError):
                    evaluation.prepare(output, root=self.root / "missing", **options)
                self.assertFalse(output.exists())
                with self.assertRaises(ValueError):
                    review_case.invoke_reviewer(self.root, self.root / "response", b"fixture", self.root, **options)
                process.assert_not_called()
        self.assertEqual(self.calls_read(), [])

    def test_invalid_cli_selections_fail_before_resolving_repo_or_writing_outputs(self):
        for option, value in (("--model", "--flag"), ("--model", ""),
                              ("--provider", "missing_provider"), ("--provider", "https://invalid"),
                              ("--reasoning-effort", "invented")):
            output = self.root / "invalid-cli"
            for command in (self.review_command(output),
                            [sys.executable, "-B", self.source / "evaluate_review_diff.py",
                             "prepare", "--output", str(output)]):
                with self.subTest(command=command, option=option, value=value):
                    result = subprocess.run(command + [option, value], capture_output=True, timeout=10)
                    self.assertEqual(result.returncode, 2)
                    self.assertFalse(output.exists())
        self.assertEqual(self.calls_read(), [])

    def test_missing_model_flag_fails_preflight_without_model_reservation(self):
        self.configure_fake(HELP.replace("--model ", ""))
        output = self.root / "incompatible"
        subprocess.run(self.review_command(output, {"model": "fixture-model"}), capture_output=True, timeout=15)
        self.assertEqual(self.calls_read(), [["--version"], ["exec", "--help"]])
        result = evaluation.read_json(output / "resultado.json")
        self.assertEqual(result["revisor"]["estado"], "cli_incompatible")
        self.assertFalse((output / "reserva.json").exists())
        self.assertEqual(result["configuracion_revisor"]["argumentos_cli"], [])

    def test_response_evidence_is_separate_from_requested_and_has_minimal_provenance(self):
        self.events.write_text(json.dumps([{"type": "response.completed", "response": {
            "model": "served-model", "provider": "served-provider", "reasoning": {"effort": "low"},
            "id": "PRIVATE_RESPONSE", "output": [{"text": "PRIVATE_OUTPUT"}]}}]))
        output = self.root / "observed"
        subprocess.run(self.review_command(output, SELECTED), check=True, capture_output=True, timeout=15)
        trace = evaluation.read_json(output / "resultado.json")["configuracion_revisor"]
        self.assertEqual(trace["solicitada"]["modelo"], "fixture-model")
        self.assertEqual(trace["efectiva"]["modelo"], "served-model")
        self.assertEqual(trace["efectiva"]["proveedor"], "served-provider")
        self.assertEqual(trace["efectiva"]["esfuerzo"], "low")
        self.assertEqual(len(trace["efectiva"]["procedencia"]), 3)
        self.assertTrue(all(p["linea"] == 1 and p["archivo"] == "eventos.jsonl"
                            and p["evento"] == "response.completed" for p in trace["efectiva"]["procedencia"]))
        self.assertNotIn("PRIVATE", json.dumps(trace))

    def test_conflicting_effective_values_stay_unknown_and_provider_is_not_inferred(self):
        self.events.write_bytes(b'{"type":"response.completed","response":{"model":"one"}}\n'
                               b'{"type":"response.completed","response":{"model":"two"}}\n')
        effective = configuration.effective_from_events(self.events)
        self.assertEqual(effective["modelo"], "no consta")
        self.assertEqual(effective["proveedor"], "no consta")
        self.assertEqual(len(effective["procedencia"]), 2)

    def test_unencodable_or_oversized_metadata_does_not_break_utf8_recording(self):
        path = self.root / "eventos.jsonl"
        path.write_bytes(b"x" * (configuration.MAX_EVENT_LINE + 1) +
                         b'{"type":"response.completed","response":{"model":"false"}}\n' +
                         b'{"type":"response.completed","response":{"model":"\\ud800","provider":"safe"}}\n')
        effective = configuration.effective_from_events(path)
        self.assertEqual(effective["modelo"], "no consta")
        self.assertEqual(effective["proveedor"], "safe")
        review_diff.json_bytes(effective)

    def test_manifest_and_frozen_arguments_inconsistencies_stop_before_launch(self):
        experiment = self.prepare(**SELECTED)
        manifest_path = experiment / "preparacion.json"
        original = evaluation.read_json(manifest_path)
        changed = copy.deepcopy(original)
        changed["configuracion_solicitada"]["modelo"] = "other"
        evaluation.save_json(manifest_path, changed)
        with self.assertRaisesRegex(ValueError, "manifiesto"):
            self.run_campaign(experiment)
        self.assertFalse((experiment / "lanzamiento").exists())
        evaluation.save_json(manifest_path, original)
        path = experiment / "preparacion/configuracion-revisor.json"
        frozen = evaluation.read_json(path)
        frozen["argumentos_cli"] = []
        evaluation.save_json(path, frozen)
        original["sha256"] = snapshot_tree(experiment / "preparacion")
        evaluation.save_json(manifest_path, original)
        with self.assertRaisesRegex(ValueError, "argumentos inconsistentes"):
            self.run_campaign(experiment)
        self.assertFalse((experiment / "lanzamiento").exists())
        self.assertEqual(self.calls_read(), [])

    def test_changed_selection_or_raw_command_cannot_be_hidden_by_rehashing_records(self):
        experiment = self.prepare(**SELECTED)
        self.assertEqual(self.run_campaign(experiment)["estado"], "completada")
        launch_path = experiment / "lanzamiento/resultado.json"
        launch = evaluation.read_json(launch_path)
        first = experiment / "lanzamiento/caso_01"
        result = evaluation.read_json(first / "resultado.json")
        result["revisor"]["comando"] += ["--model", "other"]
        result["configuracion_revisor"] = configuration.trace(SELECTED, result["revisor"], first/"revisor/eventos.jsonl")
        evaluation.save_json(first / "resultado.json", result)
        launch["casos"][0]["sha256"] = snapshot_tree(first)
        evaluation.save_json(launch_path, launch)
        _, entries = evaluation.archives(experiment)
        self.assertEqual(entries[0][1], "fallo_tecnico")
        self.assertIn("comando original", entries[0][3])
        raw = evaluation.read_json(first / "revisor/resultado.json")
        raw["comando"] = result["revisor"]["comando"]
        evaluation.save_json(first / "revisor/resultado.json", raw)
        launch["casos"][0]["sha256"] = snapshot_tree(first)
        evaluation.save_json(launch_path, launch)
        _, entries = evaluation.archives(experiment)
        self.assertEqual(entries[0][1], "fallo_tecnico")
        self.assertIn("selección congelada", entries[0][3])

    def test_historical_preparation_and_records_without_new_fields_still_score(self):
        experiment = self.root / "legacy"
        expected = evaluation.check(experiment, root=self.source)
        manifest = evaluation.read_json(experiment / "preparacion.json")
        (experiment / "preparacion/configuracion-revisor.json").unlink()
        manifest["version"] = 1
        manifest["sha256"] = snapshot_tree(experiment / "preparacion")
        evaluation.save_json(experiment / "preparacion.json", manifest)
        launch = evaluation.read_json(experiment / "lanzamiento/resultado.json")
        launch["preparacion_sha256"] = digest((experiment / "preparacion.json").read_bytes())
        for item in launch["casos"]:
            folder = experiment / "lanzamiento" / item["id"]
            result_file = folder / "resultado.json"
            if result_file.exists():
                result = evaluation.read_json(result_file)
                result.pop("version_registro")
                result.pop("configuracion_revisor")
                evaluation.save_json(result_file, result)
                item["sha256"] = snapshot_tree(folder)
        evaluation.save_json(experiment / "lanzamiento/resultado.json", launch)
        judgments = evaluation.read_json(experiment / "juicios_sinteticos.json")
        judgments["lanzamiento_sha256"] = digest((experiment / "lanzamiento/resultado.json").read_bytes())
        with patch.object(review_case, "validate_codex_provider", side_effect=AssertionError("No consultar proveedores históricos")), \
                patch.object(evaluation, "validate_codex_provider", side_effect=AssertionError("No consultar proveedores históricos")):
            actual = evaluation.score(experiment, judgments)
        self.assertEqual(actual["totales"], expected["totales"])

    def test_removed_provider_is_rejected_before_reservation_but_does_not_block_reading(self):
        experiment = self.prepare(**SELECTED)
        (self.home / "config.toml").unlink()
        evaluation.validate_preparation(experiment)
        with self.assertRaisesRegex(ValueError, "Proveedor no configurado"):
            self.run_campaign(experiment)
        self.assertFalse((experiment / "lanzamiento").exists())
        self.assertEqual(self.calls_read(), [])

    def test_provider_headers_inside_private_multiline_values_are_not_configuration(self):
        config = self.home / "config.toml"
        for quote in ('"""', "'''"):
            with self.subTest(quote=quote):
                config.write_text(f'note = {quote}\n[model_providers.fixture_provider]\n{quote}\n')
                with self.assertRaises(ValueError):
                    review_case.validate_codex_provider("fixture_provider")
                with config.open("a") as stream:
                    stream.write('[model_providers."fixture_provider"] # Proveedor válido; comentario privado\n')
                review_case.validate_codex_provider("fixture_provider")
        config.write_text('#' + 'x' * (256 * 1024) + '\n[model_providers.fixture_provider]\n')
        with self.assertRaises(ValueError):
            review_case.validate_codex_provider("fixture_provider")
        self.assertEqual(self.calls_read(), [])

    def test_changed_frozen_selection_is_detected_without_rehashing(self):
        experiment = self.prepare(**SELECTED)
        path = experiment / "preparacion/configuracion-revisor.json"
        frozen = evaluation.read_json(path)
        frozen["seleccion"]["model"] = "changed"
        evaluation.save_json(path, frozen)
        with self.assertRaisesRegex(ValueError, "Preparación alterada"):
            self.run_campaign(experiment)
        self.assertFalse((experiment / "lanzamiento").exists())
        self.assertEqual(self.calls_read(), [])

    def test_requested_value_cannot_be_used_to_fabricate_effective_evidence(self):
        output = self.root / "unproven"
        subprocess.run(self.review_command(output, SELECTED), check=True, capture_output=True, timeout=15)
        record = evaluation.read_json(output / "resultado.json")
        record["configuracion_revisor"]["efectiva"]["modelo"] = SELECTED["model"]
        with self.assertRaisesRegex(ValueError, "configuración ausente o inconsistente"):
            configuration.validate_trace(record, SELECTED, output / "revisor/eventos.jsonl")


if __name__ == "__main__":
    unittest.main()
