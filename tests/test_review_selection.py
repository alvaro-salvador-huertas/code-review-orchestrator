from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import errno
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from case_evidence import snapshot_tree
from evals.compare_review_runs.fixtures import build_cases, materials_for, write_review
import find_review_runs


PROJECT = Path(__file__).resolve().parents[1]
SOURCE = "src/informe final.py"
IMPACT = "El subtotal siempre empieza en cero."


class ReviewSelection(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.area = Path(area.name)
        self.repo = build_cases(self.area / "datos", [{
            "id": "revisiones guardadas",
            "older": {"files": {SOURCE: "subtotal = 1\n"}, "findings": []},
            "later": {"files": {SOURCE: "subtotal = 0\n"}, "findings": [(SOURCE, 1, IMPACT)]}}])
        self.archive = self.repo.parent / "revisiones guardadas"
        self.old = (self.archive / "older").rename(self.archive / "z inicial")
        self.new = (self.archive / "later").rename(self.archive / "a cálculo")
        self.inventory = self.repo.parent / "inventario.json"
        self.plan = self.area / "pareja elegida.json"

    def cli(self, script, *args):
        return subprocess.run([sys.executable, "-B", PROJECT / script, *args],
                              cwd=self.area, capture_output=True, text=True, timeout=15)

    def scan(self, *args):
        result = self.cli("find_review_runs.py", "--root", self.archive, "--inventory", "--format", "json", *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.inventory.write_text(result.stdout)
        return json.loads(result.stdout)

    def select(self, older=None, later=None, target=None):
        return self.cli("select_review_runs.py", "--inventario", self.inventory,
                        "--anterior", (older or self.old).relative_to(self.inventory.parent),
                        "--posterior", later or self.new, "--guardar", target or self.plan)

    def compare(self, *args):
        return self.cli("compare_review_runs.py", "--repo", self.repo, "--seleccion", self.plan, "--format", "json", *args)

    def rejected(self, result, detail):
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn(detail, result.stderr)

    def test_explicit_roles_survive_reordering_and_reopening(self):
        before = snapshot_tree(self.archive)
        data = self.scan("--selected-path", SOURCE)
        self.assertEqual([r["directorio"] for r in data["registros"]], [str(self.new), str(self.old)])
        frozen = self.inventory.read_bytes()
        ok = self.select()
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn("anterior:", ok.stdout)
        self.assertEqual(self.inventory.read_bytes(), frozen)
        original = self.plan.read_bytes()
        data["registros"].reverse()
        self.inventory.write_text(json.dumps(data))
        target = self.area / "segundo plan.json"
        self.assertEqual(self.select(target=target).returncode, 0)
        self.assertEqual(original, target.read_bytes())
        self.plan = self.plan.rename(self.area / "plan trasladado.json")
        pair = self.compare("--ci")
        self.assertEqual((pair.returncode, pair.stderr), (1, ""))
        direct = self.cli("compare_review_runs.py", "--repo", self.repo, "--anterior", self.old,
                          "--posterior", self.new, "--format", "json", "--ci")
        self.assertEqual((pair.returncode, pair.stdout), (direct.returncode, direct.stdout))
        result = json.loads(pair.stdout)
        for role, location in (("anterior", self.old), ("posterior", self.new)):
            expected = json.loads((location / "materiales.json").read_bytes())["commit_candidato"]
            self.assertEqual(result[role]["commits"]["candidato"], expected)
        hit, = result["solo_posterior"]
        self.assertEqual((hit["archivo"], hit["impacto"]), (SOURCE, IMPACT))
        self.assertEqual(original, self.plan.read_bytes())
        self.assertEqual(before, snapshot_tree(self.archive))

    def test_copies_and_two_reports_for_one_candidate_are_chosen_by_location(self):
        copy = self.archive / "copia"
        shutil.copytree(self.new, copy)
        alternate = self.archive / "otra selección"
        sha = json.loads((self.new / "materiales.json").read_bytes())
        materials = materials_for({"files": {"prueba.py": "total = 1\n"}},
                                  sha["commit_candidato"], sha["commit_base"], {})
        write_review(alternate, materials, [])
        self.scan()
        ok = self.select(self.new, copy)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn("misma evidencia archivada", ok.stdout)
        self.assertEqual(self.compare().returncode, 0)
        entries = json.loads(self.plan.read_bytes())["revisiones"]
        self.assertEqual(entries["anterior"]["huella"], entries["posterior"]["huella"])
        self.assertNotEqual(entries["anterior"]["directorio"], entries["posterior"]["directorio"])
        self.plan = self.area / "otra pareja.json"
        self.assertEqual(self.select(self.new, alternate).returncode, 0)
        result = json.loads(self.compare().stdout)
        self.assertEqual(result["anterior"]["commits"], result["posterior"]["commits"])
        self.assertEqual([result[r]["archivos"] for r in ("anterior", "posterior")], [[SOURCE], ["prueba.py"]])

    def test_partial_inventory_only_permits_two_verified_complete_reports(self):
        stopped = self.archive / "detenida"
        write_review(stopped, None, [], incomplete=True)
        inaccessible = self.archive / "sin acceso"
        inaccessible.mkdir()
        scandir = os.scandir

        def selective_scandir(path):
            if Path(path) == inaccessible:
                raise PermissionError(errno.EACCES, "Permiso denegado", str(path))
            return scandir(path)

        errors = StringIO()
        with self.inventory.open("w") as out, redirect_stdout(out), redirect_stderr(errors), \
                patch("os.scandir", side_effect=selective_scandir):
            code = find_review_runs.main(["--root", str(self.archive), "--inventory",
                                          "--selected-path", SOURCE, "--format", "json"])
        self.assertEqual(code, 1)
        self.assertIn(str(inaccessible), errors.getvalue())
        data = json.loads(self.inventory.read_bytes())
        self.assertEqual((data["sin_clasificar"], [i["directorio"] for i in data["incidencias"]]),
                         (1, [str(inaccessible)]))
        self.rejected(self.select(later=stopped), "consulta incompleta")
        self.assertFalse(self.plan.exists())
        self.assertEqual(self.select().returncode, 0)
        self.assertEqual(json.loads(self.plan.read_bytes())["estado_inventario"], "incompleta")
        self.assertEqual(json.loads(self.compare().stdout)["anterior"]["hallazgos"], 0)
        self.scan()
        target = self.area / "incompleto.json"
        self.rejected(self.select(later=stopped, target=target), "fallo_tecnico")
        self.assertFalse(target.exists())

    def test_rejects_stale_identity_even_with_same_commits_and_finding_count(self):
        self.scan()
        self.assertEqual(self.select().returncode, 0)
        path = self.new / "resultado.json"
        original = path.read_bytes()
        path.write_bytes(original + b"\n")
        self.rejected(self.compare(), "posterior")
        path.write_bytes(original)
        moved = self.new.rename(self.archive / "trasladada")
        self.rejected(self.compare(), str(self.new))
        shutil.copytree(self.old, self.new)
        self.rejected(self.select(target=self.area / "obsoleto.json"), "datos del inventario")
        self.assertFalse((self.area / "obsoleto.json").exists())
        self.scan()
        self.plan = self.area / "nueva.json"
        self.assertEqual(self.select(later=moved).returncode, 0)
        self.assertEqual(self.compare().returncode, 0)
        (moved / "resultado.json").write_text(json.dumps({"estado": "interrumpida", "respuesta": None, "revisor": None}))
        self.rejected(self.compare(), "interrumpida")

    def test_rejects_ambiguous_locations_and_preserves_destinations(self):
        data = self.scan()
        self.rejected(self.select(self.new, self.new), "ubicaciones distintas")
        self.assertFalse(self.plan.exists())
        frozen = self.inventory.read_bytes()
        self.rejected(self.select(target=self.inventory), "destino ya existe")
        self.assertEqual(self.inventory.read_bytes(), frozen)
        self.rejected(self.select(target=self.new / "extra.json"), "fuera de los dos registros")
        self.assertFalse((self.new / "extra.json").exists())
        data["registros"].append(data["registros"][0])
        self.inventory.write_text(json.dumps(data))
        self.rejected(self.select(), "duplicada")
        self.assertFalse(self.plan.exists())

    def test_consumer_rejects_changed_roles_and_incompatible_arguments(self):
        self.scan()
        self.assertEqual(self.select().returncode, 0)
        self.rejected(self.compare("--anterior", self.old), "--seleccion")
        output = self.area / "decisiones.json"
        self.rejected(self.compare("--generar-decisiones", output), "--seleccion")
        self.assertFalse(output.exists())
        plan = json.loads(self.plan.read_bytes())
        entries = plan["revisiones"]
        entries["anterior"], entries["posterior"] = entries["posterior"], entries["anterior"]
        self.plan.write_text(json.dumps(plan))
        self.rejected(self.compare(), "ubicaciones y los roles")
        del entries["posterior"]
        self.plan.write_text(json.dumps(plan))
        self.rejected(self.compare(), "anterior y posterior")

    def test_stale_inventory_cannot_bypass_diff_identity(self):
        data = self.scan()
        result = self.new / "resultado.json"
        record = json.loads(result.read_bytes())
        row = next(r for r in data["registros"] if r["directorio"] == str(self.new))
        record["diff_local"] = {"base": row["commit_base"], "candidato": "a" * 40}
        result.write_text(json.dumps(record))
        current = self.cli("find_review_runs.py", "--root", self.archive, "--inventory", "--format", "json")
        self.assertEqual(current.returncode, 1)
        issue, = json.loads(current.stdout)["incidencias"]
        self.assertEqual(issue["directorio"], str(self.new))
        self.rejected(self.select(), issue["detalle"])
        self.assertFalse(self.plan.exists())

        record["diff_local"]["candidato"] = row["commit_candidato"]
        result.write_text(json.dumps(record))
        self.assertEqual(self.select().returncode, 0)
        record["diff_local"]["base"] = row["commit_candidato"]
        result.write_text(json.dumps(record))
        self.rejected(self.compare(), "posterior")

    def test_rejects_contradictory_inventory_without_discarding_valid_partial_queries(self):
        data = self.scan()
        other = dict(data["registros"][0], directorio=str(self.archive / "otra"))
        alternate_path = f"{self.new.parent}/./{self.new.name}"
        cases = {
            "recuento": {"registros": [*data["registros"], dict(other, hallazgos=None)]},
            "colisión": {"estado": "incompleta", "incidencias": [{"directorio": str(self.new), "detalle": "Ilegible"}]},
            "contador": {"estado": "incompleta", "sin_clasificar": 1},
            "incidencia": {"estado": "incompleta", "incidencias": [{"directorio": str(self.old)}]},
            "misma incidencia": {"estado": "incompleta", "incidencias": [{"directorio": alternate_path,
                                                                         "detalle": "Ilegible"}]},
            "misma fila": {"registros": [*data["registros"], dict(data["registros"][0], directorio=alternate_path)]},
        }
        for name, changes in cases.items():
            with self.subTest(case=name):
                target = self.area / f"{name}.json"
                self.inventory.write_text(json.dumps({**data, **changes}))
                self.rejected(self.select(target=target), "inventario")
                self.assertFalse(target.exists())

    def test_reserved_invocation_keeps_its_bytes_in_the_fingerprint(self):
        record_path = self.old / "resultado.json"
        record = json.loads(record_path.read_bytes())
        record["revisor"].update(procedencia="doble_local", invocaciones=1)
        record_path.write_text(json.dumps(record))
        reservation = self.old / "reserva.json"
        reservation.write_text('{"max_invocaciones": 1}')
        self.scan()
        self.assertEqual(self.select().returncode, 0)
        self.assertEqual(self.compare().returncode, 0)
        reservation.write_bytes(reservation.read_bytes() + b"\n")
        self.rejected(self.compare(), "anterior")
