"""Recorridos de la ventana con QtTest, Git local y hogar desechable."""

from importlib.util import find_spec
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from code_review_orchestrator.desktop import git_state, session
from evals.compare_review_runs.fixtures import git_fixture
from process_environment import base_environment


HAS_QT = find_spec("PySide6") is not None
if HAS_QT:
    from PySide6.QtCore import QEvent, QMimeData, QTimer, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QPushButton, QLabel
    from code_review_orchestrator.desktop import review
    from code_review_orchestrator.desktop.window import MainWindow


class LauncherTests(unittest.TestCase):
    def test_graphical_dependencies_are_optional_and_no_screen_has_a_diagnostic(self):
        launcher = Path(__file__).resolve().parents[1] / "cro"
        for flags, diagnostic in ((["-S"], "PySide6"), ([], "gráfica" if HAS_QT else "PySide6")):
            proc = subprocess.run([sys.executable, *flags, launcher, "gui"], env=base_environment(),
                                  capture_output=True, text=True, timeout=15)
            self.assertEqual(proc.returncode, 2)
            self.assertIn(diagnostic, proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)


@unittest.skipUnless(HAS_QT, "La ventana gráfica requiere PySide6")
class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, HOME=str(self.home)))
        self.enterContext(patch.object(session.diff, "invoke_reviewer", side_effect=AssertionError))
        self.repo = self.home / "árbol local"
        self.window = MainWindow()
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.assertTrue(self.window.pool.waitForDone(10000))
        self.app.processEvents()

    def idle(self):
        deadline = time.monotonic() + 10
        while (self.window.busy or self.window.checking) and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(.005)
        self.assertFalse(self.window.busy or self.window.checking)
        self.app.processEvents()

    def open_project(self, files=None):
        bare = self.home / "git"
        ids = git_fixture(bare, [({}, None), (files or {
            "a.py": "dato", "b.py": "", "c.cpp": "", "d.h": "", "doc.md": "fuera"}, 1)])
        subprocess.run(["git", "-C", bare, "worktree", "add", "-q", "--detach",
                        self.repo, ids[2]], check=True, timeout=10)
        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(self.repo)):
            QTest.mouseClick(self.window.welcome.choose, Qt.LeftButton)
        self.idle()
        self.assertIsNotNone(self.window.source)

    def click_row(self, index, select=False):
        files = self.window.files
        point = files.visualItemRect(files.item(index)).center()
        point.setX(24 if select else 65)
        QTest.mouseClick(files.viewport(), Qt.LeftButton, pos=point)

    def test_mark_order_and_navigation_are_separate_and_edit_invalidates(self):
        self.open_project()
        w = self.window
        self.click_row(2, True)
        self.click_row(1)
        self.assertEqual(w.files.chosen, ["b.py"])
        QTest.keyClick(w.files, Qt.Key_Space)
        self.click_row(3, True)
        self.click_row(4, True)
        self.assertTrue(w.notice.isVisible())
        self.assertEqual(w.files.chosen, ["b.py", "a.py", "c.cpp"])
        for question in ("", " ", "a\nb", "a\u00a0b", "a\u202eb", "a" * 501):
            w.question.setPlainText(question)
            self.assertFalse(w.prepare_btn.isEnabled())
        w.question.setPlainText("ó" * 500)
        QTest.keyClick(w.question, Qt.Key_Return, Qt.ControlModifier)
        self.idle()
        self.assertEqual([x["archivo"] for x in w.validated.materials["archivos"]], w.files.chosen)
        self.click_row(1)
        self.assertIn("dato", w.reader.editor.toPlainText())
        self.click_row(4)
        self.assertFalse(w.reader.editor.toPlainText())
        self.click_row(1)
        w.question.setPlainText("Otra pregunta")
        self.assertFalse(w.reader.editor.toPlainText())
        self.assertIsNone(w.validated)
        self.assertFalse(w.save_btn.isVisible())
        w.save()
        self.assertFalse(list(self.home.glob("cro-vista-*")))

    def test_cancel_save_once_interchange_and_retry_same_json(self):
        self.open_project()
        w = self.window
        self.click_row(1, True)
        QTest.keyClicks(w.question, "Pregunta")
        QTest.mouseClick(w.prepare_btn, Qt.LeftButton)
        self.idle()
        original = w.validated.data
        with patch.object(QFileDialog, "getOpenFileName", return_value=("", "")):
            w.reopen()
        with patch.object(QFileDialog, "getExistingDirectory", return_value=""):
            w.choose()
        self.assertFalse(list(self.home.glob("cro-vista-*")))
        QTest.mouseClick(w.save_btn, Qt.LeftButton)
        QTest.mouseClick(w.save_btn, Qt.LeftButton)
        w.save()
        self.idle()
        saved, = self.home.glob("cro-vista-*/vista.json")
        self.assertEqual(saved.read_bytes(), original)
        self.assertTrue(w.folder_btn.isVisible())
        with (patch.object(QFileDialog, "getOpenFileName", return_value=(str(saved), "")) as first,
              patch.object(QFileDialog, "getExistingDirectory", side_effect=[str(self.home), str(self.repo)])):
            w.reopen()
            self.idle()
            self.assertEqual(w.validated.data, original)
            self.assertEqual(w.saved, saved)
            self.assertIn("dato", w.reader.editor.toPlainText())
            self.assertIn("se conserva", w.message.text())
            QTest.mouseClick(w.retry_btn, Qt.LeftButton)
            self.idle()
            first.assert_called_once()
        self.assertEqual(w.validated.origin, "history")
        self.assertIn("dato", w.reader.editor.toPlainText())
        self.assertFalse(w.save_btn.isVisible())
        self.assertTrue(w.question.isReadOnly())

    def test_invalid_open_preserves_reader_selection_report_and_save(self):
        self.prepare_one()
        w = self.window
        w.save()
        self.idle()
        w.present_report(review.Outcome("available", summary="Informe anterior"))
        w.back()
        w.reader.tabs.setCurrentIndex(3)
        w.question.selectAll()
        w.reader.editor.verticalScrollBar().setValue(3)
        w.change_theme()

        def state():
            return (w.source, w.validated, w.saved, w.name.text(), w.files.chosen.copy(),
                    w.files.currentRow(), w.question.textCursor().selectedText(),
                    w.reader.tabs.currentIndex(), w.reader.editor.toPlainText(),
                    w.reader.editor.verticalScrollBar().value(), w.report.outcome, w.dark)

        previous = state()
        (self.repo / "sub").mkdir()
        broken = self.home / "alterado.json"
        broken.write_text("{}")
        with patch.object(QFileDialog, "getExistingDirectory", return_value=""):
            w.retry_folder(w.saved)
        for action, operation in (
                ("inspect", lambda: session.inspect(self.home)),
                ("inspect", lambda: session.inspect(self.home / "missing")),
                ("inspect", lambda: session.inspect(self.repo / "sub")),
                ("inspect", lambda: self.fail_permission()),
                ("reopen", lambda: session.reopen(self.repo, broken)),
                ("reopen", lambda: session.reopen(self.repo, self.home / "missing.json"))):
            w.start(action, operation)
            self.assertFalse(w.review_btn.isEnabled())
            self.idle()
            self.assertEqual(previous, state())
            self.assertTrue(w.notice.isVisible())
            self.assertTrue(w.review_btn.isEnabled())
            w.dismiss.click()
        w.show_btn.click()
        self.assertIs(w.stack.currentWidget(), w.report)
        w.start("inspect", lambda: session.inspect(self.home))
        self.idle()
        self.assertIs(w.stack.currentWidget(), w.report)

    @staticmethod
    def fail_permission():
        raise PermissionError()

    def test_empty_corrupt_and_initial_commit_cannot_displace_draft(self):
        self.open_project()
        w = self.window
        self.click_row(1, True)
        w.question.setPlainText("Borrador")
        original = w.source
        other = self.home / "otro"
        env = dict(base_environment(), HOME=str(self.home), GIT_CONFIG_NOSYSTEM="1")

        def git(*args):
            subprocess.run(["git", "-c", "user.name=Fixture", "-c",
                            "user.email=fixture@example.invalid", *args], env=env, check=True, timeout=10)

        def rejected():
            w.start("inspect", lambda: session.inspect(other))
            self.idle()
            self.assertIs(w.source, original)
            self.assertEqual(w.question.toPlainText(), "Borrador")
            self.assertEqual(w.files.chosen, ["a.py"])
            self.assertTrue(w.prepare_btn.isEnabled())

        git("init", "-q", "-b", "inicio", other)
        rejected()
        git("-C", other, "commit", "-qm", "inicial", "--allow-empty")
        rejected()
        (other / ".git/HEAD").write_text("corrupto")
        rejected()
        other.rename(self.home / "movido")
        rejected()

    def test_replacement_is_validated_first_and_only_latest_wins(self):
        self.prepare_one()
        w = self.window
        previous = w.validated
        gate = threading.Event()
        self.addCleanup(gate.set)
        w.start("demo", lambda: (gate.wait(5), session.demo())[1])
        w.start("inspect", lambda: session.inspect(self.home))
        self.idle()
        gate.set()
        self.assertTrue(w.pool.waitForDone(5000))
        self.app.processEvents()
        self.assertIs(w.validated, previous)
        with patch.object(w, "replace_allowed", side_effect=[False, True]):
            w.start("inspect", lambda: session.inspect(self.repo))
            self.idle()
            self.assertIs(w.validated, previous)
            w.start("inspect", lambda: session.inspect(self.repo))
            self.idle()
        self.assertFalse(w.files.chosen)
        self.assertFalse(w.question.toPlainText())
        self.assertIsNone(w.validated)

    def test_home_owns_the_only_decision_even_if_open_finishes_in_modal_loop(self):
        self.open_project()
        w = self.window
        self.click_row(2, True)
        self.click_row(1, True)
        QTest.keyClicks(w.question, "Borrador")
        w.prepare()
        self.idle()
        original = w.validated
        selected = w.files.chosen.copy()
        w.reader.tabs.setCurrentIndex(2)
        other = self.home / "otra"
        subprocess.run(["git", "-C", self.home / "git", "worktree", "add", "-q",
                        "--detach", other, w.source.candidate], check=True, timeout=10)
        inspected = session.inspect(other)
        saved = session.save(original)
        history = session.reopen(self.repo, saved)
        for action, result, accept in (("inspect", inspected, False), ("reopen", history, False),
                                       ("latest", inspected, False), ("inspect", None, False),
                                       ("inspect", inspected, True)):
            with self.subTest(action=action, accept=accept):
                if action == "reopen":
                    w.present_report(review.Outcome("available", summary="Anterior"))
                entered, gate = threading.Event(), threading.Event()
                observations = []

                def delayed():
                    entered.set()
                    gate.wait(5)
                    if result is None:
                        raise PermissionError
                    return result

                def resolve():
                    dialogs = [d for d in self.app.topLevelWidgets() if isinstance(d, QDialog)
                               and d.isVisible() and d.windowTitle() == "Cambiar de revisión"]
                    observations.append(len(dialogs))
                    for dialog in dialogs:
                        dialog.accept() if accept else dialog.reject()

                def finish_in_modal():
                    w.return_home()  # Ignorar una segunda orden durante la decisión.
                    gate.set()
                    observations.append(w.pool.waitForDone(5000))
                    QTimer.singleShot(0, resolve)

                w.start(action, delayed)
                self.assertFalse(w.pair.isEnabled())
                w.pair.click()
                self.assertTrue(entered.wait(5))
                QTimer.singleShot(0, finish_in_modal)
                w.return_home()
                self.idle()
                self.assertEqual(observations, [True, 1])
                self.assertIsNone(self.app.activeModalWidget())
                self.assertIsNone(w.replacement)
                self.assertTrue(w.split.isEnabled())
                self.assertTrue(w.pair.isEnabled())
                if accept:
                    self.assertIsNone(w.source)
                    self.assertEqual(w.pages.currentIndex(), 0)
                else:
                    self.assertIs(w.validated, original)
                    self.assertEqual(w.files.chosen, selected)
                    self.assertEqual(w.question.toPlainText(), "Borrador")
                    self.assertTrue(w.question.document().isUndoAvailable())
                    if action == "inspect" and result:
                        self.assertEqual(w.reader.tabs.currentIndex(), 2)
                    else:
                        self.assertIs(w.stack.currentWidget(), w.report)

    def test_close_rejects_replacement_and_cancelled_picker_supersedes_open(self):
        self.prepare_one()
        w = self.window
        original = w.validated
        for picker in (w.choose, w.reopen):
            w.start("inspect", lambda: session.inspect(self.repo))
            with (patch.object(QFileDialog, "getExistingDirectory", return_value=""),
                  patch.object(QFileDialog, "getOpenFileName", return_value=("", ""))):
                picker()
            self.assertTrue(w.pool.waitForDone(5000))
            self.idle()
            self.assertIs(w.validated, original)
            self.assertTrue(w.review_btn.isEnabled())
        QTimer.singleShot(0, w.close)
        w.return_home()
        self.assertIsNone(w.replacement)
        self.assertIsNone(self.app.activeModalWidget())
        self.assertFalse(w.isVisible())

    def test_picker_returning_after_close_cannot_start_another_open(self):
        w = self.window

        def pick(*args):
            w.close()
            return str(self.repo)

        with (patch.object(QFileDialog, "getExistingDirectory", side_effect=pick) as directory,
              patch.object(QFileDialog, "getOpenFileName", side_effect=lambda *a: (pick(), "")),
              patch.object(w, "start") as start):
            w.choose()
            w.show()
            w.reopen()
            directory.assert_called_once()
            w.show()
            w.retry_folder(self.home / "vista.json")
            start.assert_not_called()

    def test_mime_diagnosis_utf16_cancel_apply_undo_and_redo(self):
        self.prepare_one()
        w = self.window
        q = w.question
        q.selectAll()
        mime = QMimeData()
        mime.setText("  🚀e\u0301\xa0niño\u200btotal\nfin")
        q.insertFromMimeData(mime)
        original = q.document().toRawText()
        self.assertIsNone(w.validated)
        self.assertIn("posición 6", w.note.text())
        self.assertIn("U+00A0", w.note.text())
        self.assertIn("3 caracteres", w.note.text())
        w.locate.click()
        self.assertEqual(q.textCursor().selectionStart(), 6)
        self.assertEqual(q.textCursor().selectedText(), "\xa0")
        w.locate.click()
        self.assertEqual(q.textCursor().selectedText(), "\u200b")
        anchor, position = q.textCursor().anchor(), q.textCursor().position()
        QTimer.singleShot(0, lambda: self.app.activeModalWidget().reject())
        w.correct.click()
        self.assertEqual(q.document().toRawText(), original)
        QTimer.singleShot(0, lambda: self.app.activeModalWidget().accept())
        w.correct.click()
        final = "  🚀e\u0301 niño total fin"
        self.assertEqual(q.document().toRawText(), final)
        self.assertEqual((q.textCursor().anchor(), q.textCursor().position()), (anchor, position))
        q.undo()
        self.assertEqual(q.document().toRawText(), original)
        self.assertFalse(w.prepare_btn.isEnabled())
        q.redo()
        self.assertEqual(q.document().toRawText(), final)
        w.prepare()
        self.idle()
        self.assertEqual(w.validated.materials["criterios"], [final.strip(" ")])
        self.assertEqual(review.freeze(w.validated).criterion, final.strip(" "))

    def test_plain_mime_parameters_preserve_bom_selection_and_undo(self):
        self.prepare_one()
        w = self.window
        q = w.question
        text = "\ufeff¿Qué 🚀e\u0301? \ufeff"
        for fmt in ("text/plain", "text/plain;charset=utf-8", "text/plain;charset=UTF-8",
                    'Text/Plain; format=flowed; Charset="UTF-8"', "text/plain; charset = utf8"):
            with self.subTest(fmt=fmt):
                mime = QMimeData()
                mime.setData(fmt, text.encode())
                mime.setHtml("<b>otro</b>")
                self.assertTrue(q.canInsertFromMimeData(mime))
                q.selectAll()
                q.insertFromMimeData(mime)
                self.assertEqual(q.document().toRawText(), text)
                self.assertIsNone(w.validated)
                self.assertIn("posición 1", w.note.text())
                self.assertFalse(w.prepare_btn.isEnabled())
                q.undo()
                self.assertEqual(q.toPlainText(), "Pregunta")
                q.redo()
                self.assertEqual(q.document().toRawText(), text)
                q.undo()
        for reverse in (True, False):
            mime = QMimeData()
            mime.setData("text/plain", ("Pregunta" if reverse else "\ufeffPregunta").encode())
            mime.setData("text/plain;charset=UTF-8", ("\ufeffPregunta" if reverse else "Pregunta").encode())
            q.selectAll()
            q.insertFromMimeData(mime)
            self.assertEqual(q.document().toRawText(), "\ufeffPregunta")
        mime = QMimeData()
        mime.setText("Niño\t🚀\u00a0e\u0301\nA\u200dB\u202e")
        mime.setHtml("<i>otro</i>")
        q.selectAll()
        q.insertFromMimeData(mime)
        self.assertEqual(q.document().toRawText(), mime.text().replace("\n", "\u2029"))
        self.assertFalse(w.correct.isVisible())
        q.setReadOnly(True)
        self.assertFalse(q.canInsertFromMimeData(mime))
        q.insertFromMimeData(mime)
        self.assertEqual(q.document().toRawText(), mime.text().replace("\n", "\u2029"))

    def test_empty_invalid_or_ambiguous_mime_does_not_replace_user_text(self):
        self.prepare_one()
        w = self.window
        q = w.question
        previous = w.validated
        q.selectAll()
        self.assertFalse(q.canInsertFromMimeData(None))
        for fmt, raw in (("text/plain;charset*=utf-8;charset*0=utf-8", b"Pregunta"),
                         ("text/plain", b""), ("text/plain", b"\xff"),
                         ("text/plain;charset=utf-8", b"\xef\xbb\xbf\x80"),
                         ("text/plain;charset=utf-16", b"x\x00"),
                         ("text/plain;charset=UTF-8", b"otra")):
            mime = QMimeData()
            if raw == b"otra":
                mime.setText("Pregunta")
            mime.setData(fmt, raw)
            w.notice.hide()
            q.insertFromMimeData(mime)
            self.assertEqual(q.textCursor().selectedText(), "Pregunta")
            self.assertIs(w.validated, previous)
            if raw:
                self.assertTrue(w.notice.isVisible())
                self.assertIn("UTF-8", w.message.text())
        for order in ((0, 1, 2), (2, 1, 0)):
            mime = QMimeData()
            for n in order:
                mime.setData(f"text/plain;version={n}", ("\ufeff" * n + "Pregunta").encode())
            w.notice.hide()
            q.insertFromMimeData(mime)
            self.assertTrue(w.notice.isVisible())
            self.assertEqual(q.textCursor().selectedText(), "Pregunta")
            self.assertIs(w.validated, previous)
        mime = QMimeData()
        mime.setData("text/plain;charset=ISO-8859-1", b"Ni\xf1o")
        q.insertFromMimeData(mime)
        self.assertEqual(q.toPlainText(), "Niño")

    def test_location_matches_selection_after_edits_and_beyond_position_cache(self):
        self.open_project()
        w = self.window
        q = w.question
        q.setPlainText("A\xa0B\u202eC")
        for number, code, name, position in ((1, "00A0", "no separable", 2),
                                              (2, "202E", "bidireccional", 4),
                                              (1, "00A0", "no separable", 2)):
            w.locate.click()
            self.assertEqual(q.textCursor().selectedText(), chr(int(code, 16)))
            for fragment in (f"{number} de 2", f"U+{code}", name, f"posición {position}"):
                self.assertIn(fragment, w.note.text())
        q.insertPlainText("🚀")
        w.locate.click()
        self.assertIn("1 de 1", w.note.text())
        self.assertIn("posición 4", w.note.text())
        self.assertEqual(q.textCursor().selectionStart(), 4)
        self.assertEqual(q.textCursor().selectedText(), "\u202e")
        q.setPlainText("🚀" + "\u200b" * 500 + "\U000e0001")
        for _ in range(501):
            w.locate.click()
        self.assertEqual(q.textCursor().selectionStart(), 502)
        self.assertEqual(q.textCursor().selectionEnd(), 504)
        self.assertIn("501 de 501", w.note.text())
        self.assertIn("U+E0001", w.note.text())
        self.assertIn("posición 502", w.note.text())
        w.locate.click()
        self.assertIn("1 de 501", w.note.text())
        self.assertEqual(q.textCursor().selectionStart(), 2)

    def test_bom_manual_controls_and_length(self):
        self.open_project()
        w = self.window
        mime = QMimeData()
        mime.setData("text/plain", "\ufefftexto".encode())
        w.question.insertFromMimeData(mime)
        self.assertIn("U+FEFF", w.note.text())
        w.question.setPlainText("a\u202eb")
        self.assertTrue(w.locate.isVisible())
        self.assertFalse(w.correct.isVisible())
        w.question.setPlainText("x" * 501)
        self.assertIn("Retira 1 carácter", w.note.text())
        self.assertEqual(w.counter.text(), "501 / 500")

    def test_demo_theme_and_no_save(self):
        w = self.window
        QTest.mouseClick(w.welcome.demo, Qt.LeftButton)
        self.idle()
        self.assertIn("-subtotal = 1\n+subtotal = 0", w.reader.editor.toPlainText())
        QTest.mouseClick(w.switch, Qt.LeftButton)
        self.assertFalse(w.dark)
        self.assertFalse(w.save_btn.isVisible())
        w.save()
        self.assertFalse(list(self.home.glob("cro-vista-*")))

    def test_checkout_demo_navigation_and_no_real_actions(self):
        w = self.window
        with (patch.object(git_state, "check", side_effect=AssertionError) as status,
              patch.object(review, "locate", side_effect=AssertionError) as locate):
            w.welcome.advanced.click()
            self.idle()
            self.assertIn("Ejemplo simulado", w.phase.text())
            self.assertEqual(len(w.files.chosen), 3)
            for path in w.files.chosen:
                w.focus_file(path)
                self.assertEqual(w.reader.file["archivo"], path)
            w.confirm()
            w.save()
            self.assertIsNone(w.consent)
            self.assertFalse(w.save_btn.isVisible())
            self.assertFalse(w.review_btn.isVisible())
            w.show_btn.click()
            link, = [b for b in w.report.findChildren(QPushButton) if "Línea" in b.text()]
            link.click()
            self.assertEqual(w.reader.editor.textCursor().selectedText(), "shipping = shipping_fee(subtotal)")
            self.assertEqual(w.reader.editor.textCursor().blockNumber(), 5)
            self.assertIn("sin IA", w.phase.text())
            w.brand.click()
            w.welcome.demo.click()
            self.idle()
            self.assertIn("+subtotal = 0", w.reader.editor.toPlainText())
            status.assert_not_called()
            locate.assert_not_called()

    def test_excluded_only_is_not_selectable(self):
        self.open_project({"fuera.md": "dato"})
        w = self.window
        self.assertIn("Ningún", w.title.text())
        self.assertFalse(w.prepare_btn.isEnabled())
        self.click_row(1, True)
        self.assertFalse(w.files.chosen)

    def test_failed_validation_cannot_restore_previous_detail(self):
        self.open_project({"a.py": "dato", "b.py": "\x00"})
        w = self.window
        self.click_row(1, True)
        w.question.setPlainText("Pregunta")
        w.prepare()
        self.idle()
        self.assertIsNotNone(w.validated)
        self.click_row(2, True)
        w.prepare()
        self.idle()
        self.assertIsNone(w.validated)
        self.assertTrue(w.notice.isVisible())
        self.assertFalse(w.reader.editor.toPlainText())

    def test_late_jobs_after_edit_project_change_or_close_are_ignored(self):
        self.open_project()
        w = self.window
        self.click_row(1, True)
        w.question.setPlainText("Pregunta")
        ready = session.prepare(w.source, ["a.py"], "Pregunta")
        for transition in ("edit", "switch", "close"):
            started, release = threading.Event(), threading.Event()

            def delayed(*args):
                started.set()
                release.wait(timeout=10)
                return ready

            with patch.object(session, "prepare", delayed), patch.object(w, "replace_allowed", return_value=True):
                w.prepare()
                try:
                    self.assertTrue(started.wait(timeout=5))
                    if transition == "edit":
                        w.question.setPlainText("Cambio")
                    elif transition == "switch":
                        w.start("demo", session.demo)
                        self.idle()
                    else:
                        w.close()
                finally:
                    release.set()
                self.assertTrue(w.pool.waitForDone(5000))
                self.app.processEvents()
            if transition == "switch":
                self.assertEqual(w.validated.origin, "demo")
                w.start("inspect", lambda: session.inspect(self.repo))
                self.idle()
                self.click_row(1, True)
                w.question.setPlainText("Pregunta")
            else:
                self.assertIsNone(w.validated)
                self.assertFalse(w.reader.editor.toPlainText())

    def prepare_one(self):
        self.open_project({"a.py": "dato", "extra.py": "", "README.md": "fuera"})
        self.click_row(1, True)
        self.window.question.setPlainText("Pregunta")
        self.window.prepare()
        self.idle()
        self.assertIsNotNone(self.window.validated)

    def test_confirmation_is_single_use_enter_escape_and_changes_never_send(self):
        self.prepare_one()
        w = self.window
        with (patch.object(review, "locate", return_value=self.home / "codex"),
              patch.object(review, "execute") as execute):
            w.review_btn.click()
            self.app.processEvents()
            dialog = w.consent
            scope = dialog.selection.toPlainText()
            for item in (w.source.base, w.source.candidate, "Pregunta", "1. a.py",
                         "Elegibles sin seleccionar (1)", "extra.py", "Excluidos (1)", "README.md"):
                self.assertIn(item, scope)
            for target in (dialog.cancel, dialog.send):
                target.setFocus()
                QTest.keyClick(target, Qt.Key_Return)
                self.assertIs(w.consent, dialog)
            QTest.keyClick(dialog, Qt.Key_Escape)
            self.assertIsNone(w.consent)
            w.confirm()
            old = w.consent
            w.question.setPlainText("Otro criterio")
            self.assertIsNone(w.consent)
            self.assertIsNone(w.validated)
            old.accept()
            execute.assert_not_called()
        with patch.object(review, "locate", return_value=None):
            w.prepare()
            self.idle()
            w.confirm()
            self.assertFalse(w.consent.send.isEnabled())
            w.consent.cancel.click()
            self.assertTrue(w.save_btn.isEnabled())

    def test_wait_for_one_delayed_result_and_follow_validated_citation(self):
        self.prepare_one()
        w = self.window
        gate, entered = threading.Event(), threading.Event()

        def wait(attempt, executable):
            entered.set()
            gate.wait(timeout=10)
            return review.Outcome("available", summary="<b>Texto plano</b>", findings=[{
                "archivo": "a.py", "lado": "candidato", "linea": 1, "evidencia": "dato",
                "impacto": "Revisar", "comprobacion": "Contrastar",
            }])

        with (patch.object(review, "locate", return_value=self.home / "codex"),
              patch.object(review, "execute", side_effect=wait) as execute):
            w.confirm()
            dialog = w.consent
            self.idle()
            dialog.send.click()
            dialog.send.click()
            try:
                while not entered.wait(.01) and w.checking:
                    self.app.processEvents()
                self.assertTrue(entered.wait(timeout=5))
                self.assertFalse(w.close())
                self.assertIn("envío", w.message.text())
                self.assertFalse(w.question.isEnabled())
                w.home()
                w.confirm()
                self.assertEqual(w.busy, "review")
                self.assertIsNone(w.consent)
            finally:
                gate.set()
            self.idle()
            execute.assert_called_once()
            self.assertIs(w.stack.currentWidget(), w.report)
            text, = [v for v in w.report.findChildren(QLabel) if "<b>" in v.text()]
            self.assertEqual(text.textFormat(), Qt.PlainText)
            jump, = [b for b in w.report.findChildren(QPushButton) if "Línea" in b.text()]
            jump.click()
            self.assertEqual(w.reader.tabs.currentIndex(), 2)
            self.assertEqual(w.reader.editor.textCursor().selectedText(), "dato")
            w.show_btn.click()
            w.report.back_btn.click()
            self.assertEqual(w.reader.tabs.currentIndex(), 0)
            w.confirm()
            self.assertNotEqual(dialog.attempt.id, w.consent.attempt.id)
            w.consent.cancel.click()
            w.files.toggle(w.files.item(2))
            self.assertIsNone(w.report.outcome)
            execute.assert_called_once()

    def test_pinned_view_rechecks_at_consent_and_requires_a_new_decision(self):
        self.prepare_one()
        w = self.window
        original = w.validated
        with (patch.object(review, "locate", return_value=self.home / "codex"),
              patch.object(review, "execute", return_value=review.Outcome("available")) as execute):
            w.confirm()
            self.idle()
            dialog = w.consent
            self.assertTrue(dialog.send.isEnabled())
            (self.repo / "a.py").write_text("sin confirmar")
            dialog.send.click()
            with patch.object(QFileDialog, "getOpenFileName") as browse:
                self.assertFalse(dialog.browse_btn.isEnabled())
                dialog.browse()
                browse.assert_not_called()
            self.idle()
            execute.assert_not_called()
            self.assertIn("sin commit", dialog.git.text())
            self.assertIn("de nuevo", dialog.git.text())
            self.assertIs(w.validated, original)
            self.assertFalse(dialog.send.isEnabled())
            dialog.send.click()
            self.idle()
            execute.assert_not_called()
            old_id = dialog.attempt.id
            dialog.cancel.click()
            w.confirm()
            self.idle()
            self.assertNotEqual(w.consent.attempt.id, old_id)
            self.assertIn("sin commit", w.consent.git.text())
            w.consent.send.click()
            self.idle()
            execute.assert_called_once()
            self.assertEqual(execute.call_args.args[0].data, original.data)
            self.assertIn("sin commit", w.git_note.text())

    def test_gesture_after_fast_recheck_cannot_authorize(self):
        self.prepare_one()
        w = self.window
        with (patch.object(review, "locate", return_value=self.home / "codex"),
              patch.object(review, "execute") as execute):
            for double in (True, False):
                (self.repo / "a.py").write_text("dato")
                w.confirm()
                self.idle()
                dialog = w.consent
                target = dialog.windowHandle()
                point = dialog.send.mapTo(dialog, dialog.send.rect().center())
                (self.repo / "a.py").write_text("edición local")
                QTest.mouseClick(target, Qt.LeftButton, pos=point)
                self.idle()  # La primera comprobación ya ha terminado.
                self.assertTrue(dialog.expired)
                if double:
                    QTest.mouseDClick(dialog.send, Qt.LeftButton)
                    QTest.mouseRelease(dialog.send, Qt.LeftButton)
                else:
                    QTest.mouseClick(target, Qt.LeftButton, pos=point)
                QTest.mouseClick(target, Qt.LeftButton, pos=point)
                QTest.keyClick(dialog.send, Qt.Key_Space)
                QTest.keyClick(dialog, Qt.Key_Return)
                self.idle()
                execute.assert_not_called()
                dialog.cancel.click()

    def test_change_during_consent_permanently_retires_attempt(self):
        self.prepare_one()
        w = self.window
        clean = git_state.State(known=True, head=w.source.candidate)
        unknown = git_state.State()
        with (patch.object(review, "locate", return_value=self.home / "codex"),
              patch.object(review, "execute") as execute,
              patch.object(git_state, "check", return_value=clean) as check):
            for field, value in (("head", "a" * 40), ("branch", b"otra"), ("staged", True),
                                 ("modified", True), ("untracked", True), ("unknown", None),
                                 ("recovery", None)):
                with self.subTest(field=field):
                    initial = unknown if field == "recovery" else clean
                    check.return_value = initial
                    w.confirm()
                    self.idle()
                    dialog = w.consent
                    if field in ("unknown", "recovery"):
                        check.return_value = unknown if field == "unknown" else clean
                    else:
                        check.return_value = git_state.State(**{**vars(clean), field: value})
                    if field == "branch":
                        self.app.sendEvent(dialog, QEvent(QEvent.WindowDeactivate))
                        self.app.sendEvent(dialog, QEvent(QEvent.WindowActivate))
                    elif field == "staged":
                        w.refresh_git()
                    else:
                        dialog.send.click()
                    self.idle()
                    self.assertTrue(dialog.expired)
                    self.assertIsNone(dialog.authorized_executable)
                    check.return_value = initial
                    w.refresh_git()
                    self.idle()
                    self.assertFalse(dialog.send.isEnabled())
                    dialog.verify()
                    dialog.accept()
                    self.idle()
                    execute.assert_not_called()

    def test_inflight_poll_can_veto_but_cannot_approve_or_affect_a_new_dialog(self):
        self.prepare_one()
        w = self.window
        initial = w.git
        changed = git_state.State(known=True, head=initial.head, staged=True)
        with (patch.object(review, "locate", return_value=self.home / "codex"),
              patch.object(review, "execute") as execute):
            for cancel in (False, True):
                w.confirm()
                self.idle()
                old = w.consent
                entered, release = threading.Event(), threading.Event()

                def delayed(source):
                    if not entered.is_set():
                        entered.set()
                        release.wait(5)
                        return changed
                    return initial

                with patch.object(git_state, "check", delayed):
                    w.refresh_git()
                    try:
                        self.assertTrue(entered.wait(5))
                        old.send.click()
                        self.assertTrue(w.recheck)
                        if cancel:
                            old.cancel.click()
                            w.confirm()
                    finally:
                        release.set()
                    self.idle()
                    self.assertEqual(w.consent.expired, not cancel)
                    self.assertEqual(w.consent.send.isEnabled(), cancel)
                    self.assertEqual(w.consent.checked, initial)
                    w.consent.cancel.click()
                    execute.assert_not_called()

    def test_update_is_explicit_and_never_substitutes_a_different_path(self):
        self.prepare_one()
        w = self.window
        original = w.validated
        w.latest_btn.click()
        self.idle()
        self.assertIs(w.validated, original)
        (self.repo / "extra.py").write_text("cambio")
        subprocess.run(["git", "-C", self.repo, "-c", "user.name=Fixture",
                        "-c", "user.email=fixture@example.invalid", "commit", "-qam", "nuevo"],
                       env=dict(base_environment(), HOME=str(self.home), GIT_CONFIG_NOSYSTEM="1"),
                       check=True, timeout=10)
        w.check_btn.click()
        self.idle()
        self.assertIn("HEAD distinto", w.git_note.text())
        self.assertIs(w.validated, original)
        with patch.object(w, "replace_allowed", return_value=True):
            w.latest_btn.click()
            self.idle()
        self.assertEqual(w.source.base, original.candidate)
        self.assertEqual(w.question.toPlainText(), "Pregunta")
        self.assertFalse(w.files.chosen)
        self.assertIn("a.py", w.message.text())
        self.assertIsNone(w.validated)
        self.assertFalse(w.review_btn.isVisible())

    def test_slow_state_cannot_leak_into_demo(self):
        self.prepare_one()
        w = self.window
        gate = threading.Event()
        self.addCleanup(gate.set)
        with patch.object(git_state, "check", side_effect=lambda s: (gate.wait(5), git_state.State())[1]), \
                patch.object(w, "replace_allowed", return_value=True):
            w.refresh_git()
            w.start("demo", session.demo)
            deadline = time.monotonic() + 3
            while w.busy and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(.005)
            self.assertTrue(w.checking)
            self.assertEqual(w.source.origin, "demo")
            gate.set()
            self.idle()
            self.assertIsNone(w.git)
            self.assertFalse(w.git_bar.isVisible())

    def test_close_during_save_waits_for_destination(self):
        self.prepare_one()
        w = self.window
        gate = threading.Event()
        save = session.save

        def delayed(view):
            gate.wait(timeout=10)
            return save(view)

        with patch.object(session, "save", delayed):
            w.save()
            try:
                self.assertFalse(w.close())
                self.assertIn("Guardando", w.message.text())
            finally:
                gate.set()
            self.idle()
        self.assertTrue(w.saved.exists())
        self.assertIn(w.saved.parent.name, w.note.text())

    def test_long_report_and_empty_result_stay_readable_on_small_screens(self):
        self.prepare_one()
        w = self.window
        w.resize(920, 550)
        w.present_report(review.Outcome("available", summary="a" * 1600))
        self.app.processEvents()
        self.assertTrue(any("Sin hallazgos" in x.text() for x in w.report.findChildren(QLabel)))
        self.assertEqual(w.report.scroll.horizontalScrollBar().maximum(), 0)
        self.assertGreater(w.report.scroll.verticalScrollBar().maximum(), 0)
        for status in ("technical", "timeout", "rejected", "interrupted"):
            w.present_report(review.Outcome(status, "Diagnóstico"))
            self.assertNotIn("disponible", w.report.heading.text())
