"""Interacción del lector sobre parches reales de source_diff, sin repositorios."""

from importlib.util import find_spec
import os
import unittest
from unittest.mock import patch

from code_review_orchestrator.diff_review import review_diff as diff

HAS_QT = find_spec("PySide6") is not None
if HAS_QT:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QWidget
    from code_review_orchestrator.desktop.reader import Reader
    from code_review_orchestrator.desktop.style import theme


@unittest.skipUnless(HAS_QT, "El lector gráfico requiere PySide6")
class ReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = QWidget()
        self.addCleanup(self.window.close)
        self.window.resize(590, 425)
        self.reader = Reader(self.window)
        self.reader.resize(self.window.size())
        self.editor = self.reader.editor
        theme(self.window, True)
        self.window.show()
        self.app.processEvents()

    def display(self, old, new, name="src/área de prueba.py", full=""):
        before = None if old is None else {"texto": old, "blob": "a"}
        after = None if new is None else {"texto": new, "blob": "b"}
        delta = diff.source_diff(name, before, after)
        file = {"archivo": name, "base": before, "candidato": after, "diff": delta}
        self.reader.show_file(file, full)
        self.app.processEvents()
        return delta

    def tab(self, index):
        tabs = self.reader.tabs
        QTest.mouseClick(tabs, Qt.LeftButton, pos=tabs.tabRect(index).center())
        self.app.processEvents()
        self.assertEqual(tabs.currentIndex(), index)

    def test_patch_headers_context_hunks_and_coordinates(self):
        middle = "".join(f"fila {i}\n" for i in range(20))
        delta = self.display("--inicio\n" + middle + "fin", "++inicio\nextra\n" + middle + "nuevo fin")
        self.assertEqual(self.editor.toPlainText(), delta)
        self.assertTrue(self.editor.isReadOnly())
        self.assertEqual(self.editor.rows[:7], [
            ("file", None, None), ("file", None, None), ("hunk", None, None),
            ("-", 1, None), ("+", None, 1), ("+", None, 2), (" ", 2, 3),
        ])
        self.assertEqual(self.editor.rows[-2:], [("-", 22, None), ("+", None, 23)])
        self.assertEqual(self.reader.counter.text(), "Bloque 1 de 2")
        QTest.mouseClick(self.reader.next, Qt.LeftButton)
        self.assertEqual(self.reader.counter.text(), "Bloque 2 de 2")
        self.assertEqual(self.editor.firstVisibleBlock().blockNumber(), self.reader.hunks[1])
        QTest.mouseClick(self.reader.previous, Qt.LeftButton)
        self.assertEqual(self.editor.firstVisibleBlock().blockNumber(), 2)
        self.display("subtotal = 1\n", "subtotal = 0\n")
        self.assertEqual([s.cursor.blockNumber() for s in self.editor.extraSelections()], list(range(5)))
        self.assertEqual(self.editor.rows[-1], (" ", 2, 2))

    def test_escaped_plain_text_and_full_materials_never_reescaped(self):
        source = '<img src="local">\r\n\t\\t\u202e\x1b\u2028\n'
        full = "Criterio 1\n  | \\t\nCriterio 2\n  | <b>literal</b>\n"
        name = "carpeta/" * 24 + "cálculo.py"
        self.display(source, "sin salto", name, full)
        self.assertTrue(self.reader.path.text().endswith("cálculo.py"))
        self.assertEqual(self.reader.path.toolTip(), name)
        self.assertIn("Candidato sin salto final", self.reader.note.text())
        self.tab(1)
        self.assertEqual(self.editor.toPlainText(), '<img src="local">\\r\n\\t\\\\t\\u202e\\x1b\\u2028\n')
        self.assertEqual(len(self.editor.rows), 2)
        self.tab(2)
        self.assertEqual(self.editor.toPlainText(), "sin salto")
        self.tab(3)
        self.assertEqual(self.editor.toPlainText(), full)
        self.reader.clear()
        for index in range(4):
            self.tab(index)
            self.assertEqual(self.editor.toPlainText(), "")

    def test_literal_backslashes_and_direction_controls_differ(self):
        delta = self.display("مرحبا\u202e", r"مرحبا\u202e")
        text = self.editor.toPlainText()
        self.assertIn("\u202e", delta)
        self.assertNotIn("\u202e", text)
        self.assertIn(r"-مرحبا\u202e", text)
        self.assertIn(r"+مرحبا\\u202e", text)
        self.assertEqual(self.editor.document().defaultTextOption().textDirection(), Qt.LeftToRight)

    def test_added_deleted_empty_and_missing(self):
        for old, new, missing, existing in ((None, "", 1, 2), ("", None, 2, 1)):
            self.display(old, new)
            self.assertFalse(self.reader.hunks)
            self.assertEqual(self.editor.blockCount(), 2)
            self.tab(missing)
            self.assertIn("ausente", self.editor.placeholderText())
            self.tab(existing)
            self.assertEqual(self.editor.placeholderText(), "")
            self.assertIn("vacío", self.reader.note.text())
        self.display(None, "alta\n")
        self.assertEqual(self.editor.rows[-1], ("+", None, 1))
        self.display("baja\n", None)
        self.assertEqual(self.editor.rows[-1], ("-", 1, None))

    def test_keyboard_search_forward_backward_wrap_and_escape(self):
        self.display("dato 1", "dato 2")
        self.editor.setFocus()
        QTest.keyClick(self.editor, Qt.Key_F, Qt.ControlModifier)
        query = self.reader.query
        self.assertTrue(query.hasFocus())
        QTest.keyClicks(query, "dato")
        self.assertEqual(self.editor.textCursor().selectedText(), "dato")
        self.assertEqual(self.editor.textCursor().blockNumber(), 3)
        QTest.keyClick(query, Qt.Key_Return)
        self.assertEqual(self.editor.textCursor().blockNumber(), 4)
        QTest.keyClick(query, Qt.Key_Return, Qt.ShiftModifier)
        self.assertEqual(self.editor.textCursor().blockNumber(), 3)
        QTest.mouseClick(self.reader.back, Qt.LeftButton)
        self.assertEqual(self.editor.textCursor().blockNumber(), 4)
        QTest.mouseClick(self.reader.forward, Qt.LeftButton)
        self.assertEqual(self.editor.textCursor().blockNumber(), 3)
        theme(self.window, False)
        self.reader.set_theme(False)
        self.assertEqual(self.editor.textCursor().selectedText(), "dato")
        query.setText("otro")
        self.assertEqual(self.reader.result.text(), "Sin resultados")
        QTest.keyClick(query, Qt.Key_Escape)
        self.assertFalse(self.reader.search.isVisible())
        self.assertTrue(self.editor.hasFocus())
        self.assertFalse(query.text())
