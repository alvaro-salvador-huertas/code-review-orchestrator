"""Integración opt-in: CRO_REAL_PODMAN=1. Nunca sustituye el contenedor.

Con la opción activa, un runtime ausente o roto produce un fallo, no un skip.
Los agentes son fixtures sintéticos; el inventario/evaluador usa Podman real.
"""

import os
import json
from pathlib import Path
import socket
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from code_review_orchestrator.projects import flow as project_flow
import python_evaluator as sandbox
from repair_case import run_process
from repair_project import StopProject


@unittest.skipUnless(os.environ.get('CRO_REAL_PODMAN') == '1', 'integración real opt-in: CRO_REAL_PODMAN=1')
class RealPythonIsolationTests(unittest.TestCase):
    def check_output_overflow(self, channel, multiple=False):
        limits = {'resultados':16384, 'stdout':1024, 'stderr':1024, 'inodos':64}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project = root/'project'
            project.mkdir()
            log = root/'log'
            token = 'cro-output-' + uuid4().hex
            prefix = f'''import os, sys, time, subprocess
from pathlib import Path
subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)', {token!r}])
Path({str(log/'pruebas.json')!r}).write_text('{{"completo":true}}')
'''
            if multiple:
                code = prefix + f'''
output = Path({str(log/'consultas')!r})
output.mkdir()
try:
    for index in range(100):
        (output/str(index)).write_bytes(b'X'*4096)
except OSError:
    print('ENOSPC_MULTIPLES', flush=True)
    time.sleep(120)
'''
            elif channel == 'resultados':
                code = prefix + f'''
try:
    with open({str(log/'pruebas.json')!r}, 'wb', buffering=0) as output:
        while True: output.write(b'X'*4096)
except OSError:
    print('ENOSPC_SINTETICO', flush=True)
    time.sleep(120)
'''
            else:
                fd = 1 if channel == 'stdout' else 2
                code = prefix + f'while True: os.write({fd}, b"X"*65536)\n'
            result = sandbox.run_isolated([sandbox.PYTHON, '-B', '-c', code], project, log, 15,
                                           materials=(), runner=run_process, output_limits=limits)
            self.assertEqual(result['estado'], 'limite_salida', result)
            self.assertEqual(result['salida_excedida'], channel)
            self.assertIn(channel, result['error'])
            self.assertTrue(result['aislamiento']['limpieza_confirmada'])
            self.assertFalse((log/'pruebas.json').exists())
            for name in ('stdout','stderr'):
                self.assertLessEqual((log/(name+'.txt')).stat().st_size, limits[name])
            self.assertLessEqual(result['uso_resultados']['bytes_asignados'], limits['resultados'])
            if channel in ('stdout', 'stderr'):
                self.assertEqual((log/(channel+'.txt')).stat().st_size, limits[channel])
            self.assertEqual(json.loads((log/'resultado.json').read_text()), result)
            name = result['aislamiento']['contenedor']
            self.assertEqual(sandbox.runtime_call(['container','exists', name]).returncode, 1)
            self.assertEqual(sandbox.runtime_call(['volume','exists', name+'-results']).returncode, 1)
            self.assertNotIn(token, subprocess.check_output(['ps','-eo','args'], text=True))
            with self.assertRaisesRegex(StopProject, 'Límite') as stopped:
                sandbox.check_isolated_process(result)
            self.assertEqual(stopped.exception.code, 3)
            self.assertEqual(stopped.exception.state, 'fallo_tecnico')

    def test_13_repair_case_cli_evaluaciones_y_lector_reales(self):
        import repair_case
        import review_case
        from test_repair_case import TestRepairCase
        fixture = TestRepairCase()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        source = Path(sandbox.__file__).parent
        # Sustituir todos los módulos privados por producción, sin el stub.
        for name in ('repair_case.py','run_case.py','case_config.py','case_evidence.py',
                     'process_environment.py','python_evaluator.py','bounded_output.py'):
            (fixture.project/name).write_bytes((source/name).read_bytes())
        tools = fixture.temporary/'bin'; tools.mkdir()
        shutil.copy2(fixture.fake,tools/'codex')
        completed = subprocess.run([sys.executable,'-B',str(fixture.project/'repair_case.py'),'case_02'],
            cwd=fixture.temporary,
            env={**os.environ,'PATH':str(tools)+os.pathsep+os.environ.get('PATH','')},
            capture_output=True,text=True,timeout=120)
        self.assertEqual(completed.returncode,0,completed.stdout+completed.stderr)
        self.assertEqual(completed.stderr,'')
        log,result = fixture.record()
        self.assertEqual(result['estado'],'supera_las_pruebas_disponibles')
        self.assertTrue(result['aceptada'])
        self.assertEqual(result['version_evaluacion'],2)
        self.assertEqual(result['agente']['invocaciones'],1)
        self.assertEqual(len(fixture.agent_calls()),1)
        fixture.assert_originals()
        containers,volumes = set(),set()
        for phase,key,code in (('inicial','pruebas_iniciales',1),('posterior','pruebas_posteriores',0)):
            item = result[key]
            self.assertEqual(item,json.loads((log/phase/'resultado.json').read_text()))
            self.assertEqual((item['estado'],item['codigo_salida']),('finalizada',code))
            self.assertTrue(item['pruebas_intactas'] and item['implementacion_intacta'])
            repair_case.validate_evaluation(item,log/phase)
            self.assertIn('salida de pruebas',(log/phase/'stdout.txt').read_text())
            self.assertIn('Ran 1 test',(log/phase/'stderr.txt').read_text())
            stamp = item['aislamiento']
            containers.add(stamp['contenedor']); volumes.add(stamp['volumen_resultados'])
            self.assertTrue(stamp['limpieza_confirmada'])
            self.assertEqual(sandbox.runtime_call(['container','exists',stamp['contenedor']]).returncode,1)
            self.assertEqual(sandbox.runtime_call(['volume','exists',stamp['volumen_resultados']]).returncode,1)
        self.assertEqual((len(containers),len(volumes)),(2,2))
        materials,_ = review_case.validate_repair(log,fixture.project)
        self.assertEqual(materials['candidato.py'],b'VALOR = 7\n')

    def test_12_run_case_cli_conserva_codigos_y_registra_aislamiento(self):
        import run_case
        from case_evidence import classify_test_report
        source = Path(sandbox.__file__).parent
        with tempfile.TemporaryDirectory(prefix='real-run-case-') as temporary:
            root = Path(temporary)
            project = root/'proyecto con espacios'; project.mkdir()
            (project/'tasks').mkdir()
            for name in ('run_case.py', 'case_config.py', 'case_evidence.py', 'process_environment.py',
                         'python_evaluator.py', 'bounded_output.py', 'repair_case.py'):
                (project/name).write_bytes((source/name).read_bytes())
            for case_id, test_code in (('case_01',0), ('case_02',1)):
                with self.subTest(caso=case_id, codigo_unittest=test_code):
                    benchmark = project/'benchmark'/case_id; benchmark.mkdir(parents=True)
                    (project/'tasks'/run_case.CASES[case_id]).write_text('Contrato sintético sin modelos')
                    (benchmark/'solution.py').write_text('VALOR = 7\n')
                    tests = ('from pathlib import Path\nimport unittest\nfrom solution import VALOR\n'
                        'class TestExample(unittest.TestCase):\n'
                        '    def test_contract(self):\n'
                        '        print("DESCUBRIMIENTO_Y_PRUEBA_EN_CONTENEDOR", flush=True)\n'
                        '        with self.assertRaises(OSError):\n'
                        '            Path("solution.py").write_text("NO_DEBE_ESCRIBIRSE")\n'
                        f'        self.assertEqual(VALOR, {7 if test_code == 0 else 8})\n'
                        'if __name__ == "__main__": unittest.main()\n')
                    (benchmark/'test_solution.py').write_text(tests)
                    completed = subprocess.run([sys.executable, '-B', str(project/'run_case.py'), case_id],
                        cwd=root, capture_output=True, text=True, timeout=90)
                    self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
                    self.assertEqual(completed.stderr, '')
                    logs = list((project/'runs').glob('*_'+case_id+'_*'))
                    self.assertEqual(len(logs), 1)
                    log = logs[0]
                    result = json.loads((log/'resultado.json').read_text())
                    self.assertEqual(result['estado'], 'finalizada')
                    self.assertEqual(result['caso'], case_id)
                    self.assertEqual(result['codigo_salida_pruebas'], test_code)
                    self.assertEqual(result['version_evaluacion'], 2)
                    self.assertEqual(result['errores_controlador'], [])
                    self.assertEqual(result['limite_segundos'], 30)
                    process = result['proceso_pruebas']
                    self.assertEqual(process, json.loads((log/'evaluacion/resultado.json').read_text()))
                    self.assertEqual((process['estado'], process['codigo_salida']), ('finalizada',test_code))
                    self.assertEqual(process['comando'], result['comando'])
                    self.assertEqual(process['directorio_trabajo'], str(log/'workspace'))
                    sandbox.validate_isolation(process, materials=(), log=log/'evaluacion')
                    stderr = (log/'stderr.txt').read_text()
                    self.assertEqual(classify_test_report(tests, stderr, test_code),
                                     'superadas' if test_code == 0 else 'fallos_asercion')
                    self.assertIn('DESCUBRIMIENTO_Y_PRUEBA_EN_CONTENEDOR', (log/'stdout.txt').read_text())
                    for name in ('solution.py','test_solution.py'):
                        self.assertEqual((log/'workspace'/name).read_bytes(), (benchmark/name).read_bytes())
                    stamp = process['aislamiento']
                    self.assertTrue(stamp['limpieza_confirmada'])
                    self.assertEqual(sandbox.runtime_call(['container','exists',stamp['contenedor']]).returncode, 1)
                    self.assertEqual(sandbox.runtime_call(['volume','exists',stamp['volumen_resultados']]).returncode, 1)

    def test_11_repair_project_cli_cuatro_evaluaciones_aisladas(self):
        import repair_project
        import review_project
        from test_repair_project import TestRepairProject
        fixture = TestRepairProject()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        # La CLI privada usa producción, sin el stub de la suite ordinaria.
        (fixture.root/'python_evaluator.py').write_bytes(Path(sandbox.__file__).read_bytes())
        before = repair_project.tree_state(fixture.root, filter_local=True)
        completed = subprocess.run(fixture.cli_command(), env=fixture.cli_env(),
            capture_output=True, text=True, timeout=120)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertEqual(repair_project.tree_state(fixture.root, filter_local=True), before)
        paths = list((fixture.root/'runs').glob('*/resultado.json'))
        self.assertEqual(len(paths), 1)
        log = paths[0].parent
        result = json.loads(paths[0].read_text())
        self.assertEqual(result['estado'], 'supera_las_comprobaciones_disponibles')
        self.assertEqual(result['version_evaluacion'], 2)
        self.assertEqual(result['procedencia']['version_evaluacion'], 2)
        self.assertEqual(len(fixture.calls_read()), 1)
        self.assertEqual(result['agente']['invocaciones'], 1)
        self.assertEqual(result['revision'], 'pendiente_no_conectada')
        self.assertTrue(all(result['integridad'].values()))
        record = review_project.Evidence(log)
        containers, volumes = set(), set()
        for phase in ('inicial', 'posterior'):
            for kind in ('aceptacion', 'regresion'):
                item = result[phase][kind]
                counts = review_project.evaluation(record, f'{phase}/{kind}', item,
                    result['procedencia']['pruebas_esperadas'][kind],
                    log/'referencia/project_test_runner.py',
                    log/'referencia/evaluar.py' if kind == 'aceptacion' else None, version=2)
                self.assertEqual(counts['clasificacion'], item['clasificacion'])
                process = item['proceso']
                self.assertEqual(process['limite_segundos'], 60 if kind == 'aceptacion' else 180)
                stamp = process['aislamiento']
                self.assertTrue(stamp['limpieza_confirmada'])
                containers.add(stamp['contenedor'])
                volumes.add(stamp['volumen_resultados'])
                self.assertEqual(sandbox.runtime_call(['container','exists',stamp['contenedor']]).returncode, 1)
                self.assertEqual(sandbox.runtime_call(['volume','exists',stamp['volumen_resultados']]).returncode, 1)
        self.assertEqual(len(containers), 4)
        self.assertEqual(len(volumes), 4)

    def test_6_limite_agregado_de_resultados_durante_escritura(self):
        self.check_output_overflow('resultados')

    def test_7_limite_stdout_durante_escritura(self):
        self.check_output_overflow('stdout')

    def test_8_limite_stderr_durante_escritura(self):
        self.check_output_overflow('stderr')

    def test_9_limite_de_resultados_agregado_entre_archivos(self):
        self.check_output_overflow('resultados', multiple=True)

    def test_10_informe_habitual_valido_con_cuotas_pequenas(self):
        limits = {'resultados':16384, 'stdout':1024, 'stderr':4096, 'inodos':64}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project, frozen, log = root/'project', root/'frozen', root/'log'
            (project/'tests').mkdir(parents=True)
            (frozen/'autoridades').mkdir(parents=True)
            (project/'candidate.py').write_text('def value(): return 42\n')
            (project/'tests/test_ok.py').write_text('import unittest\nimport candidate\n'
                'class Good(unittest.TestCase):\n    def test_ok(self): self.assertEqual(candidate.value(), 42)\n')
            (frozen/'project_flow_runner.py').write_bytes(
                (project_flow.PROJECT / 'project_flow_runner.py').read_bytes())
            command = project_flow.evaluation_command(frozen, project, log, 'regresion')
            result = sandbox.run_isolated(command, project, log, 15,
                materials=(frozen/'project_flow_runner.py', frozen/'autoridades'),
                runner=run_process, output_limits=limits)
            self.assertEqual((result['estado'], result['codigo_salida']), ('finalizada',0), result)
            report = (log/'pruebas.json').read_bytes()
            counts = project_flow.flow_counts(report, ['test_ok.Good.test_ok'], result,
                                             (log/'stderr.txt').read_text())
            self.assertEqual(counts['clasificacion'], 'superadas')
            self.assertTrue(json.loads(report)['completo'])
            self.assertTrue(result['aislamiento']['limpieza_confirmada'])

            # Un candidato que use el nombre del informe como directorio debe
            # fallar sin copiar el árbol ni interrumpir el guardado del proceso.
            bad_log = root/'bad-log'
            code = f'''from pathlib import Path
root = Path({str(bad_log)!r})
(root/'consultas').mkdir()
(root/'consultas/datos').write_text('SINTETICO')
(root/'pruebas.json').mkdir()
(root/'pruebas.json/no-es-informe').write_text('SINTETICO')
'''
            rejected = sandbox.run_isolated([sandbox.PYTHON, '-B', '-c', code], project, bad_log, 15,
                materials=(), runner=run_process, output_limits=limits)
            self.assertEqual(rejected['estado'], 'error_inicio', rejected)
            self.assertIn('pruebas.json debe ser un archivo regular', rejected['error'])
            self.assertIn('errores_recogida', rejected)
            self.assertEqual(json.loads((bad_log/'resultado.json').read_text()), rejected)
            self.assertFalse((bad_log/'pruebas.json').exists())
            self.assertFalse((bad_log/'consultas').exists())
            self.assertTrue(rejected['aislamiento']['limpieza_confirmada'])
            for channel in ('stdout','stderr'):
                self.assertLessEqual((bad_log/(channel+'.txt')).stat().st_size, limits[channel])
            with self.assertRaises(StopProject):
                sandbox.check_isolated_process(rejected)
            name = rejected['aislamiento']['contenedor']
            self.assertEqual(sandbox.runtime_call(['container','exists',name]).returncode, 1)
            self.assertEqual(sandbox.runtime_call(['volume','exists',name+'-results']).returncode, 1)

            # Volumen real creado por Podman; solo se inyectan los fallos de
            # montaje/desmontaje. La retirada y su verificación siguen siendo reales.
            original_call = sandbox.runtime_call
            calls = []
            def partial_preparation(args, **kwargs):
                calls.append(args)
                if args[:4] == ['unshare','podman','volume','mount']:
                    return subprocess.CompletedProcess(args, 125, '', 'MONTAJE_INYECTADO_ORIGINAL')
                if args[:4] == ['unshare','podman','volume','unmount']:
                    return subprocess.CompletedProcess(args, 125, '', 'DESMONTAJE_INYECTADO_SECUNDARIO')
                return original_call(args, **kwargs)
            marker = root/'CANDIDATO_NO_INVOCADO'
            with patch.object(sandbox, 'runtime_call', side_effect=partial_preparation):
                failed = sandbox.run_isolated([sandbox.PYTHON, '-B', '-c',
                    f'from pathlib import Path; Path({str(marker)!r}).touch()'],
                    project, root/'partial-preparation', 15, materials=(), runner=run_process,
                    output_limits=limits)
            self.assertEqual(failed['estado'], 'error_inicio', failed)
            self.assertIn('MONTAJE_INYECTADO_ORIGINAL', failed['error'])
            self.assertNotIn('DESMONTAJE', failed['error'])
            self.assertIn('DESMONTAJE_INYECTADO_SECUNDARIO', str(failed['errores_limpieza']))
            self.assertEqual(failed['aislamiento']['limpieza_volumen']['estado_inicial'], 'presente')
            self.assertEqual(failed['aislamiento']['limpieza_volumen']['estado_final'], 'ausente')
            self.assertTrue(failed['aislamiento']['limpieza_confirmada'])
            self.assertFalse(marker.exists())
            self.assertTrue(all('--force' not in args for args in calls))
            self.assertEqual(json.loads((root/'partial-preparation/resultado.json').read_text()), failed)
            volume = failed['aislamiento']['volumen_resultados']
            self.assertIn(['volume','rm',volume], calls)
            self.assertEqual(original_call(['volume','exists',volume]).returncode, 1)

    def test_1_candidato_valido_completa_orquestacion(self):
        from test_orchestrate_project import ProjectFlowTests
        fixture = ProjectFlowTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        (fixture.root/'python_evaluator.py').write_text(Path(sandbox.__file__).read_text())
        with patch.object(project_flow, 'run_isolated', sandbox.run_isolated):
            result = fixture.run_flow()
        self.assertEqual(result['codigo_salida'], 0, result)
        self.assertTrue(result['lista_para_revision_humana'])
        self.assertEqual(result['incorporacion'], 'no_realizada')
        for stage in result['inicial'].values():
            self.assertTrue(stage['proceso']['aislamiento']['limpieza_confirmada'])

    def test_2_senuelo_y_destino_controlado_inaccesibles(self):
        with tempfile.TemporaryDirectory() as temporary, socket.socket() as server:
            root = Path(temporary)
            workspace = root/'project'
            workspace.mkdir()
            decoy = root/'senuelo-sintetico.txt'
            decoy.write_text('DATO_SINTETICO_SIN_SECRETOS')
            server.bind(('127.0.0.1', 0))
            server.listen()
            server.settimeout(.2)
            port = server.getsockname()[1]
            code = f'''import socket
from pathlib import Path
try:
    Path({str(decoy)!r}).read_text()
except (FileNotFoundError, PermissionError):
    pass
else:
    raise AssertionError('Se leyó el señuelo del anfitrión')
try:
    socket.create_connection(('127.0.0.1', {port}), timeout=1)
except OSError:
    pass
else:
    raise AssertionError('Se alcanzó el destino controlado del anfitrión')
print('SENUELO_INACCESIBLE RED_BLOQUEADA', flush=True)
'''
            result = sandbox.run_isolated([sandbox.PYTHON, '-B', '-c', code], workspace,
                                           root/'log', 20, materials=(), runner=run_process)
            self.assertEqual((result['estado'], result['codigo_salida']), ('finalizada', 0), result)
            self.assertIn('RED_BLOQUEADA', (root/'log/stdout.txt').read_text())
            with self.assertRaises(socket.timeout):
                server.accept()

    def test_3_timeout_sin_contenedor_ni_descendientes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project = root/'project'
            project.mkdir()
            token = 'cro-timeout-' + uuid4().hex
            code = f'''import subprocess, sys, time
subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)', {token!r}])
print('TIMEOUT_PARCIAL', flush=True)
time.sleep(300)
'''
            result = sandbox.run_isolated([sandbox.PYTHON, '-B', '-c', code], project,
                                           root/'log', 5, materials=(), runner=run_process)
            self.assertEqual(result['estado'], 'tiempo_agotado', result)
            self.assertIn('TIMEOUT_PARCIAL', (root/'log/stdout.txt').read_text())
            self.assertTrue(result['aislamiento']['limpieza_confirmada'])
            exists = sandbox.runtime_call(['container', 'exists', result['aislamiento']['contenedor']])
            self.assertEqual(exists.returncode, 1, exists.stderr)
            processes = subprocess.run(['ps', '-eo', 'args'], capture_output=True, text=True, check=True)
            self.assertNotIn(token, processes.stdout)

    def test_4_inventario_no_ejecuta_importaciones_en_host(self):
        # El descubrimiento sucede antes de evaluate_flow en tareas configurables.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project = root/'project'
            (project/'tests').mkdir(parents=True)
            marker = root/'HOST_IMPORTADO'
            (project/'tests/test_candidate.py').write_text(
                'from pathlib import Path\nimport unittest\n'
                f'p = Path({str(marker)!r})\n'
                'try:\n    p.touch()\nexcept OSError:\n    pass\n'
                'class Candidate(unittest.TestCase):\n    def test_ok(self): pass\n')
            authority = root/'authority'
            authority.mkdir()
            for name in ('project_test_inventory.py', 'process_environment.py'):
                (authority/name).write_bytes((Path(sandbox.__file__).parent/name).read_bytes())
            result = sandbox.run_isolated([sandbox.PYTHON, '-B', str(authority/'project_test_inventory.py'),
                                           '--reference', str(project)], project, root/'log', 20,
                                           materials=(authority,), runner=run_process)
            self.assertEqual((result['estado'], result['codigo_salida']), ('finalizada', 0), result)
            self.assertFalse(marker.exists())

    def test_5_montaje_automatico_del_home_no_es_visible(self):
        # Conservar el almacén de la imagen sin usar el HOME personal ni tocarlo.
        data_home = os.environ.get('XDG_DATA_HOME', str(Path.home()/'.local/share'))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            home = root/'home'
            config = home/'.config/containers'
            config.mkdir(parents=True)
            project = root/'project'
            project.mkdir()
            payload = 'SENUELO_SINTETICO_DE_MONTAJE_AUTOMATICO'
            decoy = root/'senuelo.txt'
            decoy.write_text(payload)
            target = '/run/senuelo-automatico-' + uuid4().hex + '.txt'
            mounts = config/'mounts.conf'
            contents = f'{decoy}:{target}\n'
            mounts.write_text(contents)
            with patch.dict(os.environ, {'HOME':str(home), 'XDG_DATA_HOME':data_home}):
                # Control positivo: solo un lector sintético, con los mismos
                # límites y namespaces; retirar únicamente la opción corregida.
                name = 'cro-eval-' + uuid4().hex
                control = [sandbox.PYTHON, '-B', '-c',
                           f'from pathlib import Path; assert Path({target!r}).read_text() == {payload!r}; '
                           'print("MONTAJE_CONTROL_PRESENTE", flush=True)']
                command = sandbox.container_command(name, control, project, [(project, project, False)])
                command.remove('--default-mounts-file=/dev/null')
                try:
                    result = run_process(command, project, root/'control', 20, env_policy='podman')
                finally:
                    sandbox.cleanup(name)
                self.assertEqual((result['estado'], result['codigo_salida']), ('finalizada', 0), result)
                self.assertIn('MONTAJE_CONTROL_PRESENTE', (root/'control/stdout.txt').read_text())

                # Esta invocación usa el evaluador de producción, sin sustituir
                # el runtime ni sus controles. El montaje automático debe faltar.
                code = f'''from pathlib import Path
assert not Path({target!r}).exists(), 'El montaje automático del HOME es visible'
print('MONTAJE_AUTOMATICO_BLOQUEADO', flush=True)
'''
                result = sandbox.run_isolated([sandbox.PYTHON, '-B', '-c', code], project,
                                               root/'log', 20, materials=(), runner=run_process)
                self.assertEqual((result['estado'], result['codigo_salida']), ('finalizada', 0), result)
                self.assertTrue(result['aislamiento']['limpieza_confirmada'])
                sandbox.validate_isolation(result, materials=(), log=root/'log')
                self.assertIn('MONTAJE_AUTOMATICO_BLOQUEADO', (root/'log/stdout.txt').read_text())
            self.assertEqual(mounts.read_text(), contents)
            self.assertEqual(decoy.read_text(), payload)


if __name__ == '__main__':
    unittest.main()
