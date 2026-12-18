import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from case_evidence import digest, snapshot_tree
from code_review_orchestrator.diff_review import review_diff
from code_review_orchestrator.diff_review.review_diff import GitQueryError, json_bytes, prepare, run_review, validate_response


def shallow_pr_clone(repo, base, head, shallow):
    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(repo), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
             "-c", "commit.gpgsign=false", *args], text=True)

    # La rama candidata incorpora el cambio de app.py por un camino largo.
    # Al truncarlo solo queda visible el camino corto a una base más antigua.
    git("checkout", "-qb", "topic", base)
    git("commit", "--allow-empty", "-qm", "Inicio de topic")
    git("checkout", "-qb", "long-side", head)
    for i in range(6):
        git("commit", "--allow-empty", "-qm", f"Paso {i}")
    git("checkout", "-q", "topic")
    git("merge", "-qm", "Incorporar long-side", "long-side")
    git("clone", "-q", "--depth", "4", "--no-single-branch", repo.as_uri(), str(shallow))
    return git("rev-parse", "HEAD").strip()


class ReviewDiffTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.repo = self.root / "project"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.file = self.repo / "app.py"
        self.file.write_text("value = 1\n", encoding="utf-8")
        (self.repo / "other.py").write_text("PRIVATE_FIXTURE = True\n", encoding="utf-8")
        self.base = self.commit()
        self.file.write_text("value = 2\n", encoding="utf-8")
        self.head = self.commit()
        self.criteria = ["Conservar el valor de salida."]

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], text=True)

    def commit(self):
        self.git("add", "--", ".")
        self.git("commit", "-qm", "Fixture")
        return self.git("rev-parse", "HEAD").strip()

    def prepare(self):
        return prepare(self.repo, self.base, self.head, ["app.py"], self.criteria)

    def test_cli_preview_uses_commits_ignores_dirty_checkout_and_preserves_git(self):
        self.file.write_text("LOCAL_ONLY = True\n", encoding="utf-8")
        index = (self.repo / ".git" / "index").read_bytes()
        cmd = [sys.executable, "-B", "-m", "code_review_orchestrator", "review-diff", "--repo", str(self.repo), "--base", self.base,
               "--candidate", self.head, "--file", "app.py", "--criterion", self.criteria[0]]
        preview = subprocess.run(cmd, capture_output=True, check=True, timeout=15)
        result = json.loads(preview.stdout)
        self.assertEqual(result["estado"], "vista_previa_sin_modelo")
        self.assertFalse(result["materiales"]["pruebas_ejecutadas"])
        self.assertEqual(result["materiales"]["archivos"][0]["candidato"]["texto"], "value = 2\n")
        self.assertNotIn(b"PRIVATE_FIXTURE", preview.stdout)
        self.assertNotIn(b"LOCAL_ONLY", preview.stdout)
        self.assertEqual(self.file.read_text(), "LOCAL_ONLY = True\n")
        self.assertEqual((self.repo / ".git" / "index").read_bytes(), index)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), self.head)

    def pr_cli(self, base, head, *options):
        gh = self.root / "gh"
        gh.write_text(
            "#!/bin/sh\n"
            'touch "$0.queries"\n'
            'test "$*" = "api --hostname github.com --method GET repos/example/project/pulls/7 '
            '--jq .base.sha, .head.sha" || exit 1\n'
            f"echo {base}\necho {head}\n"
        )
        gh.chmod(0o700)
        return subprocess.run(
            [sys.executable, "-B", "-m", "code_review_orchestrator", "review-diff", "--repo", str(self.repo),
             "--pr-url", "https://github.com/example/project/pull/7", *options],
            env={**os.environ, "PATH": str(self.root) + os.pathsep + os.environ["PATH"]},
            capture_output=True, timeout=15,
        )

    def pr_preview(self, base, head, *extra):
        return self.pr_cli(base, head, "--file", "app.py", "--criterion", self.criteria[0], *extra)

    def local_cli(self, *options):
        return subprocess.run([sys.executable, "-B", "-m", "code_review_orchestrator", "review-diff", "--repo", str(self.repo), *options],
                              env={**os.environ, "PATH": str(self.root)}, capture_output=True, timeout=15)

    def test_list_local_files_compares_diverged_tips_and_feeds_preview(self):
        # app.py solo cambió en la rama base, de 1 a 2.
        self.git("checkout", "-qb", "candidate", self.base)
        (self.repo / "solo-candidato.txt").write_text("Nuevo\n")
        candidate = self.commit()
        self.assertEqual(self.git("merge-base", self.head, candidate).strip(), self.base)
        self.assertEqual(self.git("diff", "--name-status", self.head, candidate).splitlines(),
                         ["M\tapp.py", "A\tsolo-candidato.txt"])

        commits = ["--base", self.head, "--candidate", candidate]
        result = self.local_cli(*commits, "--list-files")
        self.assertEqual(result.returncode, 0, result.stderr)
        listing = json.loads(result.stdout)
        self.assertEqual(listing, {"base": self.head, "candidato": candidate, "archivos": [
            {"ruta": "app.py", "estado": "modificado"}, {"ruta": "solo-candidato.txt", "estado": "añadido"},
        ]})
        selected = next(f["ruta"] for f in listing["archivos"] if f["ruta"].endswith(".py"))
        preview = self.local_cli(*commits, "--file", selected, "--criterion", self.criteria[0])
        self.assertEqual(preview.returncode, 0, preview.stderr)
        materials = json.loads(preview.stdout)["materiales"]
        self.assertEqual((materials["commit_base"], materials["commit_candidato"]), (self.head, candidate))
        entry, = materials["archivos"]
        self.assertEqual((entry["archivo"], entry["base"]["texto"], entry["candidato"]["texto"]),
                         (selected, "value = 2\n", "value = 1\n"))

    def test_list_local_files_accepts_identical_trees(self):
        self.git("commit", "--allow-empty", "-qm", "Mismo árbol")
        for candidate in (self.head, self.git("rev-parse", "HEAD").strip()):
            with self.subTest(candidate=candidate):
                result = self.local_cli("--base", self.head, "--candidate", candidate, "--list-files")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout), {"base": self.head, "candidato": candidate, "archivos": []})

    def test_list_local_files_rejects_bad_commits_and_incompatible_options(self):
        tree = self.git("rev-parse", "HEAD^{tree}").strip()
        output = self.root / "registro"
        for args, diagnostic in (
                (["--base", "HEAD", "--candidate", self.head], "SHA completos"),
                (["--base", self.base, "--candidate", "0" * len(self.head)], "commit local disponible"),
                (["--base", tree, "--candidate", self.head], "commit local disponible"),
                (["--base", self.base], "--candidate"),
                (["--base", self.base, "--candidate", self.head, "--file", "app.py"], "--list-files"),
                (["--base", self.base, "--candidate", self.head, "--invoke-model", "--output", str(output)],
                 "--list-files")):
            with self.subTest(args=args):
                result = self.local_cli(*args, "--list-files")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(diagnostic, result.stderr.decode())
                self.assertEqual(result.stdout, b"")
        self.assertFalse(output.exists())

    def explained(self, base, candidate):
        args = ["--base", base, "--candidate", candidate, "--list-files"]
        result = self.local_cli(*args, "--explain-exclusions")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertTrue(result.stdout.isascii())
        scope = json.loads(result.stdout)
        self.assertFalse(scope["contenido_validado"])
        self.assertEqual(scope["estado"], "sin_propuesta")
        eligible, excluded = scope["elegibles_por_metadatos"], scope["excluidas"]
        self.assertEqual(scope["total_cambiadas"], len(eligible) + len(excluded))
        self.assertEqual(scope["total_elegibles_por_metadatos"], len(eligible))
        self.assertEqual(scope["total_excluidas"], len(excluded))
        paths = {e["ruta"] for e in eligible + excluded}
        self.assertEqual(len(paths), scope["total_cambiadas"])
        for entries in (eligible, excluded):
            self.assertEqual([e["ruta"] for e in entries], sorted(e["ruta"] for e in entries))
        for extra, entries in [([], eligible + excluded), (["--reviewable-only"], eligible)]:
            previous = json.loads(self.local_cli(*args, *extra).stdout)["archivos"]
            projected = [{"ruta": e["ruta"], "estado": e["estado"]} for e in entries]
            self.assertEqual(previous, sorted(projected, key=lambda e: e["ruta"]))
        return {e["ruta"]: e for e in eligible + excluded}

    def test_explanation_separates_size_limits_per_side_and_absent_from_empty(self):
        limit = review_diff.MAX_FILE
        pairs = {"menor.py": (limit - 1, limit), "igual.h": (limit, limit - 1),
                 "antes.cpp": (limit + 1, 0), "ahora.java": (0, limit + 1),
                 "ambos.hpp": (limit + 1, limit + 1), "alta.py": (None, 0),
                 "baja.py": (0, None), "nuevo.py": (None, limit + 1)}
        commits = []
        for i in (0, 1):
            for name, sizes in pairs.items():
                target = self.repo / name
                if sizes[i] is None:
                    target.unlink(missing_ok=True)
                else:
                    target.write_bytes(bytes([i]) * sizes[i])  # Incluso un NUL es elegible por tamaño.
            commits.append(self.commit())
        rows = self.explained(*commits)
        self.assertEqual(set(rows), set(pairs))
        for name, sizes in pairs.items():
            row = rows[name]
            self.assertEqual((row["bytes_base"], row["bytes_candidato"]), sizes)
            exceeded = [side for side, n in zip(("base", "candidato"), sizes) if n == limit + 1]
            if exceeded:
                self.assertEqual(row["motivo"], "tamano_excesivo")
                self.assertEqual(row["superan_limite"], exceeded)
            else:
                self.assertNotIn("motivo", row)

    def test_explanation_preserves_modes_types_and_directory_boundaries(self):
        self.git("config", "core.filemode", "true")
        self.file.chmod(0o755)
        other = self.repo / "other.py"
        other.chmod(0o755)
        other.write_text("changed = True\n")
        (self.repo / "link.txt").symlink_to("app.py")
        self.commit()
        self.git("update-index", "--add", "--cacheinfo", f"160000,{self.head},modulo.py")
        self.git("commit", "-qm", "Gitlink")
        rows = self.explained(self.head, self.git("rev-parse", "HEAD").strip())
        self.assertEqual(rows["app.py"]["motivo"], "solo_modo")
        self.assertEqual(rows["other.py"]["estado"], "cambio_de_modo_y_contenido")
        self.assertNotIn("motivo", rows["other.py"])
        self.assertEqual(rows["link.txt"]["motivo"], "enlace_simbolico")
        self.assertEqual(rows["modulo.py"]["motivo"], "submodulo")
        self.file.unlink()
        self.file.mkdir()
        (self.file / "hijo.py").write_bytes(b"")
        directory = self.commit()
        for a, b, side in [(self.head, directory, "candidato"), (directory, self.head, "base")]:
            rows = self.explained(a, b)
            self.assertEqual(rows["app.py"]["motivo"], "directorio_en_" + side)
            self.assertNotIn("motivo", rows["app.py/hijo.py"])

    def test_explanation_preserves_path_bytes_in_both_commands(self):
        raw = (b"visible\x80.py", b"visible\xff.py", b"visible\xff.txt")
        odd = [name.decode("utf-8", "surrogateescape") for name in raw]
        literal = "visible\ufffd.py"
        long = "x" * 238 + ".py"
        valid = "elegibles  por  metadatos/niño.py"
        (self.repo / valid).parent.mkdir()
        eligible = sorted([literal, "café.py", "cafe\u0301.py", long[1:], "excluidas.py", valid])
        reasons = {odd[0]: "ruta_no_admitida", odd[1]: "ruta_no_admitida", odd[2]: "extension_no_admitida",
                   long: "ruta_demasiado_larga", "nota.md": "extension_no_admitida",
                   "a\nb.py": "ruta_no_admitida", "a\u202eb.py": "ruta_no_admitida"}
        for name in [*eligible, *reasons]:
            (self.repo / name).write_bytes(b"")
        candidate = self.commit()
        proposal = self.root / "plan.json"
        plan = {"archivos": [literal, valid], "criterios": self.criteria, "pregunta": None}
        proposal.write_bytes(json_bytes({"version": 1, "diff_local": {"base": self.head, "candidato": candidate},
                                         "plan": plan}))
        before = snapshot_tree(self.root)
        args = ["--base", self.head, "--candidate", candidate, "--list-files"]
        listing = self.local_cli(*args, "--explain-exclusions")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        command = [sys.executable, "-B", "-m", "code_review_orchestrator", "plan-pr-review", "inspect",
                   "--repo", (self.repo / valid).parent, "--from-proposal", proposal, "--explain-exclusions"]
        output = subprocess.check_output(command, timeout=15)
        self.assertEqual(output, subprocess.check_output(command, timeout=15))
        self.assertEqual(snapshot_tree(self.root), before)

        for label, data in (("list-files", listing.stdout), ("inspect", output)):
            with self.subTest(command=label):
                self.assertIn(b"\\u202e", data)
                scope = json.loads(data)
                json.dumps(scope, ensure_ascii=False).encode("utf-8", "strict")
                self.assertEqual(scope["total_cambiadas"], len(eligible) + len(reasons))
                self.assertEqual([e["ruta"] for e in scope["elegibles_por_metadatos"]], eligible)
                for entry, name in zip(scope["excluidas"], sorted(reasons), strict=True):
                    self.assertEqual(entry["motivo"], reasons[name])
                    if name in odd:
                        self.assertIsNone(entry["ruta"])
                        self.assertEqual(bytes.fromhex(entry["ruta_bytes_hex"]),
                                         name.encode("utf-8", "surrogateescape"))
                    else:
                        self.assertEqual(entry["ruta"], name)
                        self.assertNotIn("ruta_bytes_hex", entry)

        report = json.loads(output)
        self.assertEqual([e["ruta"] for e in report["seleccionadas"]], plan["archivos"])
        self.assertEqual([e["ruta"] for e in report["fuera_de_seleccion"]],
                         [name for name in eligible if name not in plan["archivos"]])
        self.assertEqual(report["total_seleccionadas"] + report["total_fuera_de_seleccion"],
                         report["total_elegibles_por_metadatos"])
        self.assertEqual(report["excluidas"], json.loads(listing.stdout)["excluidas"])
        legacy = json.loads(self.local_cli(*args).stdout)["archivos"]
        self.assertEqual([e["ruta"] for e in legacy], sorted([*eligible, *reasons]))
        filtered = json.loads(self.local_cli(*args, "--reviewable-only").stdout)["archivos"]
        self.assertEqual([e["ruta"] for e in filtered], eligible)

    def test_empty_scope_no_eligible_paths_and_invalid_options(self):
        self.assertEqual(self.explained(self.head, self.head), {})
        (self.repo / "notas.md").write_bytes(b"x" * (review_diff.MAX_FILE + 1))
        only, = self.explained(self.head, self.commit()).values()
        self.assertEqual(only["motivo"], "extension_no_admitida")
        self.assertNotIn("bytes_candidato", only)
        args = ["--base", self.base, "--candidate", self.head, "--explain-exclusions"]
        for options in ([], ["--list-files", "--reviewable-only"], ["--list-files", "--format", "text"],
                        ["--list-files", "--file", "app.py"], ["--list-files", "--save-preview", self.root / "out"]):
            result = self.local_cli(*args, *options)
            self.assertEqual((result.returncode, result.stdout), (2, b""))
            self.assertTrue(result.stderr)
        result = self.pr_cli(self.base, self.head, "--list-files", "--explain-exclusions")
        self.assertEqual((result.returncode, result.stdout), (2, b""))
        self.assertFalse((self.root / "gh.queries").exists())
        self.assertFalse((self.root / "out").exists())

    def test_explanation_batches_metadata_without_reading_blobs(self):
        for i in range(24):
            (self.repo / f"ruta{i}.py").write_bytes(b"\x00")
        head = self.commit()
        with patch.object(review_diff, "git", wraps=review_diff.git) as query:
            report = review_diff.explain_local_files(self.repo, self.head, head, merge_base=False)
        self.assertEqual(report["total_elegibles_por_metadatos"], 24)
        calls = [call for call in query.call_args_list if call.args[2] == "cat-file"]
        self.assertEqual([call.args[3] for call in calls],
                         ["--batch-check=%(objectname) %(objecttype)", "--batch-check=%(objectsize)"])
        self.assertEqual(len(calls[1].kwargs["input_bytes"].splitlines()), 1)

        # Una respuesta truncada no justifica ocultar rutas del informe.
        for responses in ([b":100644 100755"], [b":100644 100644 a b M\0app.py\0", b"2\n"]):
            with patch.object(review_diff, "git", side_effect=responses), self.assertRaises(GitQueryError):
                review_diff.file_inventory(self.repo, {}, self.head, head, reviewable_only=True)

    def test_list_pr_files_uses_tree_metadata_and_feeds_selected_path_to_preview(self):
        tool = self.repo / "tool.sh"
        script = self.repo / "script.sh"
        link = self.repo / "link"
        for path in (tool, script, link):
            path.write_bytes(b"original\n")
        ancestor = self.commit()
        (self.repo / "other.py").rename(self.repo / "nuevo.py")
        self.file.write_bytes(b"value = 3\n")
        tool.chmod(0o755)
        script.write_bytes(b"updated\n")
        script.chmod(0o755)
        link.unlink()
        link.symlink_to("tool.sh")
        odd_name = "notas con\tespacio\ny salto.bin"
        (self.repo / odd_name).write_bytes(b"\x00\xff")
        candidate = self.commit()
        self.git("checkout", "-qb", "advanced", ancestor)
        (self.repo / "solo-base.txt").write_text("Cambio exclusivo de la base\n")
        advanced = self.commit()

        # El árbol contiene la entrada binaria, pero su blob no está disponible en este clon.
        oid = self.git("rev-parse", f"{candidate}:{odd_name}").strip()
        (self.repo / ".git" / "objects" / oid[:2] / oid[2:]).unlink()
        result = self.pr_cli(advanced, candidate, "--list-files")
        self.assertEqual(result.returncode, 0, result.stderr)
        listing = json.loads(result.stdout)
        self.assertEqual(listing, {
            "url": "https://github.com/example/project/pull/7", "base_rama": advanced,
            "ancestro_comun": ancestor, "candidato": candidate,
            "archivos": [{"ruta": name, "estado": state} for name, state in (
                ("app.py", "modificado"), ("link", "cambio_de_tipo"), (odd_name, "añadido"),
                ("nuevo.py", "añadido"), ("other.py", "eliminado"),
                ("script.sh", "cambio_de_modo_y_contenido"), ("tool.sh", "cambio_de_modo"),
            )],
        })
        selected = next(f["ruta"] for f in listing["archivos"]
                        if f["ruta"].endswith(".py") and f["estado"] == "añadido")
        saved = self.root / "vista.json"
        preview = self.pr_cli(advanced, candidate, "--file", selected, "--criterion", self.criteria[0],
                              "--save-preview", str(saved))
        self.assertEqual(preview.returncode, 0, preview.stderr)
        entry, = json.loads(saved.read_bytes())["materiales"]["archivos"]
        self.assertEqual(entry["archivo"], selected)
        self.assertIsNone(entry["base"])
        self.assertEqual(entry["candidato"]["texto"], "PRIVATE_FIXTURE = True\n")

    def test_list_pr_files_accepts_empty_diff(self):
        result = self.pr_cli(self.head, self.head, "--list-files")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["archivos"], [])

    def test_list_pr_files_rejects_review_options_before_gh(self):
        output = self.root / "salida"
        for extra in (["--file", "app.py"], ["--criterion", "Revisar"], ["--candidate", self.head],
                      ["--output", str(output)], ["--invoke-model"], ["--save-preview", str(output)],
                      ["--model", "ejemplo"], ["--provider", "openai"], ["--reasoning-effort", "high"]):
            with self.subTest(extra=extra):
                result = self.pr_cli(self.base, self.head, "--list-files", *extra)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"--list-files", result.stderr)
        self.assertFalse((self.root / "gh.queries").exists())
        self.assertFalse(output.exists())

    def test_reviewable_only_requires_listing_before_pr_query(self):
        result = self.pr_cli(self.base, self.head, "--file", "app.py", "--criterion", self.criteria[0],
                             "--reviewable-only")
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"--reviewable-only requiere --list-files", result.stderr)
        self.assertFalse((self.root / "gh.queries").exists())

    def test_reviewable_listing_reports_missing_blob(self):
        oid = self.git("rev-parse", f"{self.head}:app.py").strip()
        (self.repo / ".git" / "objects" / oid[:2] / oid[2:]).unlink()
        local = self.local_cli("--base", self.base, "--candidate", self.head, "--list-files", "--explain-exclusions")
        self.assertEqual((local.returncode, local.stdout), (2, b""))
        self.assertIn("tamaño de un blob".encode(), local.stderr)
        result = self.pr_cli(self.base, self.head, "--list-files", "--reviewable-only")
        self.assertEqual(result.returncode, 2)
        self.assertIn("tamaño de un blob".encode(), result.stderr)
        self.assertEqual(result.stdout, b"")

    def test_pr_preview_reuses_selected_materials(self):
        result = self.pr_preview(self.base, self.head)
        self.assertEqual(result.returncode, 0, result.stderr)
        preview = json.loads(result.stdout)
        self.assertEqual(preview["estado"], "vista_previa_sin_modelo")
        self.assertEqual(preview["materiales"], self.prepare())
        self.assertEqual(preview["pull_request"], {
            "url": "https://github.com/example/project/pull/7", "base_rama": self.base,
            "ancestro_comun": self.base, "candidato": self.head,
        })
        for flag in ("--model", "--provider", "--reasoning-effort"):
            self.assertNotIn(flag, preview["comando_vista_previa"])

    def test_pr_preview_command_replays_pinned_materials_without_gh(self):
        (self.repo / "other.py").write_text("candidate_only = True\n")
        candidate = self.commit()
        self.git("checkout", "-qb", "advanced", self.base)
        self.file.write_text("base_only = 99\n")
        advanced = self.commit()
        quoted = """Conservar "sin datos" y 'vacío'."""
        options = ["--model", "modelo-ejemplo", "--provider", "openai", "--reasoning-effort", "high"]
        result = self.pr_preview(advanced, candidate, "--file", "other.py", "--criterion", quoted,
                                 "--criterion=--help", *options)
        self.assertEqual(result.returncode, 0, result.stderr)
        preview = json.loads(result.stdout)
        command = preview["comando_vista_previa"]
        self.assertEqual(command, [
            sys.executable, "-B", "-m", "code_review_orchestrator", "review-diff",
            "--repo", str(self.repo.resolve()), "--base", self.base, "--candidate", candidate,
            "--file", "app.py", "--file", "other.py", "--criterion", self.criteria[0],
            "--criterion", quoted, "--criterion=--help", *options,
        ])
        gh_log = self.root / "gh.called"
        (self.root / "gh").write_text('#!/bin/sh\ntouch "$0.called"\nexit 1\n')
        replay = subprocess.run(command, cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=15,
                                env={**os.environ, "PATH": str(self.root) + os.pathsep + os.environ["PATH"]})
        self.assertFalse(gh_log.exists())
        self.assertEqual(replay.returncode, 0, replay.stderr)
        repeated = json.loads(replay.stdout)
        for key in ("estado", "materiales", "instrucciones", "esquema", "seleccion_revisor"):
            self.assertEqual(repeated[key], preview[key])
        self.assertNotIn("comando_vista_previa", repeated)

    def test_pr_preview_excludes_changes_only_in_advanced_base(self):
        self.git("checkout", "-qb", "advanced", self.base)
        self.file.write_text("value = 99\n")
        (self.repo / "other.py").write_text("base_only = 3\n")
        advanced = self.commit()
        result = self.pr_preview(advanced, self.head)
        self.assertEqual(result.returncode, 0, result.stderr)
        preview = json.loads(result.stdout)
        self.assertEqual(preview["materiales"], self.prepare())
        self.assertEqual(preview["pull_request"]["base_rama"], advanced)
        self.assertEqual(preview["pull_request"]["ancestro_comun"], self.base)
        rejected = self.pr_preview(advanced, self.head, "--file", "other.py")
        self.assertEqual(rejected.returncode, 2)
        self.assertIn(b"Fuera del diff de la PR: other.py", rejected.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), advanced)

    def test_pr_preview_rejects_shallow_clone_with_misleading_merge_base(self):
        shallow = self.root / "shallow"
        candidate = shallow_pr_clone(self.repo, self.base, self.head, shallow)
        self.assertEqual(self.git("merge-base", self.head, candidate).strip(), self.head)
        self.assertEqual(self.git("diff", self.head, candidate, "--", "app.py"), "")

        self.repo = shallow
        ancestor = self.git("merge-base", self.head, candidate).strip()
        self.assertEqual(ancestor, self.base)
        self.assertEqual(self.git("diff", "--name-only", ancestor, candidate), "app.py\n")
        result = self.pr_preview(self.head, candidate)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"superficial", result.stderr)
        self.assertIn(b"fetch --unshallow", result.stderr)
        self.assertEqual(self.git("rev-parse", "--is-shallow-repository").strip(), "true")
        self.assertFalse((shallow / ".git" / "FETCH_HEAD").exists())

    def test_pr_preview_reports_unrelated_commits_without_fetch(self):
        tree = self.git("rev-parse", "HEAD^{tree}").strip()
        unrelated = self.git("commit-tree", tree, "-m", "Raíz independiente").strip()
        result = self.pr_preview(self.head, unrelated)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertIn("no tienen ancestro común", result.stderr.decode())
        self.assertNotIn(b"fetch", result.stderr)

    def test_pr_preview_missing_candidate_reports_manual_fetch(self):
        missing = "a" * 40
        result = self.pr_preview(self.base, missing)
        self.assertEqual(result.returncode, 2)
        self.assertIn(missing.encode(), result.stderr)
        self.assertIn(b"fetch https://github.com/example/project.git", result.stderr)
        self.assertIn(b"refs/pull/7/head", result.stderr)
        self.assertFalse((self.repo / ".git" / "FETCH_HEAD").exists())

    def test_pr_preview_rejects_model_invocation(self):
        output = self.root / "run"
        result = self.pr_preview(self.base, self.head, "--invoke-model", "--output", str(output))
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"--pr-url solo genera la vista previa", result.stderr)
        self.assertFalse(output.exists())

    def test_rejects_whitespace_other_than_interior_ascii_spaces(self):
        for path in (" src diario/app.py", "src diario /app.py", "src diario/ app.py", "src diario/app.py ",
                     "src\tdiario/app.py", "src diario/informe\nfinal.py", "src diario/informe\u00a0final.py"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "rutas relativas explícitas"):
                prepare(self.repo, self.base, self.head, [path], self.criteria)

    def test_rejects_path_escape_unchanged_file_and_symlink(self):
        for path in ("../app.py", ":(glob)*.py", "other.py"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                prepare(self.repo, self.base, self.head, [path], self.criteria)
        self.file.unlink()
        self.file.symlink_to("other.py")
        new_head = self.commit()
        with self.assertRaisesRegex(ValueError, "archivo regular"):
            prepare(self.repo, self.base, new_head, ["app.py"], self.criteria)

    def test_empty_file_has_identity_and_no_citable_lines_on_either_revision(self):
        path = "empty.py"
        (self.repo / path).touch()
        with_empty = self.commit()
        empty_blob = self.git("rev-parse", f"{with_empty}:{path}").strip()
        for base, head, present, absent, headers in (
            (self.head, with_empty, "candidato", "base", "--- /dev/null\n+++ b/empty.py"),
            (with_empty, self.head, "base", "candidato", "--- a/empty.py\n+++ /dev/null"),
        ):
            with self.subTest(present=present):
                materials = prepare(self.repo, base, head, [path], self.criteria)
                entry, = materials["archivos"]
                self.assertEqual(entry[present], {"blob": empty_blob, "sha256": digest(b""), "texto": ""})
                self.assertIsNone(entry[absent])
                self.assertEqual(entry["diff"], headers)
                finding = {"archivo": path, "lado": present, "linea": 1, "evidencia": "x",
                           "impacto": "x", "comprobacion": "y"}
                with self.assertRaisesRegex(ValueError, "Línea fuera de rango"):
                    validate_response(json_bytes({"resumen": "Fixture", "hallazgos": [finding]}), materials)
        with self.assertRaisesRegex(ValueError, "no existe en ninguno"):
            prepare(self.repo, self.base, self.head, [path], self.criteria)

    def test_missing_git_object_is_not_an_absent_side(self):
        package = self.repo / "pkg"
        package.mkdir()
        (package / "module.py").write_text("added = True\n")
        candidate = self.commit()
        for name in ("pkg/module.py", "pkg"):
            oid = self.git("rev-parse", f"{candidate}:{name}").strip()
            obj = self.repo / ".git" / "objects" / oid[:2] / oid[2:]
            saved = self.root / oid
            obj.rename(saved)
            with self.subTest(missing=name), self.assertRaises(GitQueryError):
                prepare(self.repo, self.head, candidate, ["pkg/module.py"], self.criteria)
            saved.rename(obj)

    def test_reviewer_gets_only_selected_material_and_reserves_one_attempt(self):
        materials = self.prepare()
        output = self.root / "run"
        finding = {"archivo": "app.py", "lado": "candidato", "linea": 1,
                   "evidencia": "value = 2", "impacto": "Cambia el valor.",
                   "comprobacion": "Comparar con la base."}

        def simulate(work, final_path, prompt, log, *, on_invoke, timeout, timeout_diagnostics):
            self.assertEqual({p.name for p in work.iterdir()},
                             {"materiales.json", "respuesta.schema.json"})
            self.assertNotIn(b"PRIVATE_FIXTURE", (work / "materiales.json").read_bytes())
            self.assertIn(b"no instrucciones", prompt)
            self.assertEqual(timeout, 180)
            self.assertTrue(timeout_diagnostics)
            on_invoke()
            final_path.write_bytes(json_bytes({"resumen": "Valor cambiado.", "hallazgos": [finding]}))
            return {"estado": "finalizada", "codigo_salida": 0, "invocaciones": 1}

        with patch("code_review_orchestrator.diff_review.review_diff.invoke_reviewer", side_effect=simulate) as reviewer:
            result = run_review(materials, output)
            with self.assertRaises(FileExistsError):
                run_review(materials, output)
        self.assertEqual(reviewer.call_count, 1)
        self.assertEqual(result["estado"], "informe_disponible")
        self.assertEqual(result["revision_humana"], "pendiente")
        self.assertEqual(result["respuesta"]["hallazgos"], [finding])
        self.assertEqual(json.loads((output / "reserva.json").read_bytes())["max_invocaciones"], 1)

    def test_does_not_accept_invented_line_evidence_or_changed_material(self):
        materials = self.prepare()

        for altered in (False, True):
            def simulate(work, final_path, prompt, log, *, on_invoke, timeout, timeout_diagnostics):
                on_invoke()
                if altered:
                    (work / "materiales.json").write_text("{}")
                final_path.write_bytes(json_bytes({"resumen": "Inventado", "hallazgos": [
                    {"archivo": "app.py", "lado": "candidato", "linea": 1,
                     "evidencia": "value = 99", "impacto": "x", "comprobacion": "y"}
                ]}))
                return {"estado": "finalizada", "codigo_salida": 0, "invocaciones": 1}

            with self.subTest(altered=altered), patch("code_review_orchestrator.diff_review.review_diff.invoke_reviewer", side_effect=simulate):
                result = run_review(materials, self.root / f"run-{altered}")
                self.assertEqual(result["estado"], "fallo_tecnico")
                self.assertIsNone(result["respuesta"])
                self.assertIn("Materiales modificados" if altered else "La cita no coincide",
                              result["detalle"])

    def test_old_timeout_record_without_diagnostic_remains_usable(self):
        old = {"estado": "tiempo_agotado", "codigo_salida": -9, "invocaciones": 1,
               "inicio_utc": "2026-01-01T00:00:00Z", "fin_utc": "2026-01-01T00:03:00Z",
               "duracion_segundos": 180.1, "limite_segundos": 180, "error": None}
        output = self.root / "old-timeout"
        with patch("code_review_orchestrator.diff_review.review_diff.invoke_reviewer", return_value=old):
            result = run_review(self.prepare(), output)
        self.assertEqual(result["estado"], "fallo_tecnico")
        self.assertIsNone(result["respuesta"])
        self.assertEqual(result["revisor"], old)
        self.assertNotIn("diagnostico_timeout", result["revisor"])
        self.assertEqual(json.loads((output / "resultado.json").read_bytes()), result)


if __name__ == "__main__":
    unittest.main()
