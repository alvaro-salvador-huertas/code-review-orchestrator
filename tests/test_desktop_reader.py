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
    from code_review_orchestrator.desktop.reader import Reader, patch_rows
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
        delta = self.display("subtotal = 1\n", "subtotal = 0\n")
        self.assertEqual([s.cursor.blockNumber() for s in self.editor.extraSelections()], list(range(5)))
        self.assertEqual(list(patch_rows(delta))[-1], (" ", 2, 2))
        self.assertEqual(self.editor.rows[-1], (" ", None, None))
        self.assertEqual(self.editor.rows[-1].patch_labels, ("fin", "fin"))
        self.assertIn("«fin»", self.reader.note.text())

    def test_patch_marks_virtual_fragments_independently_on_both_sides(self):
        for old, new, last, totals in (
            ("x = 1\n", "x = 1\n\n", [("fin", 2), (None, "fin")], ("+1", "−0")),
            ("x = 1\n\n", "x = 1\n", [(2, "fin"), ("fin", None)], ("+0", "−1")),
            ("x", "x\n", [(1, 1), (None, "fin")], ("+0", "−0")),
            ("x\n", "x", [(1, 1), ("fin", None)], ("+0", "−0")),
            ("x\n", "", [(1, None), ("fin", "fin")], ("+0", "−1")),
            ("", "x\n", [(None, 1), ("fin", "fin")], ("+1", "−0")),
            (None, "x\n\n", [(None, 1), (None, 2)], ("+2", "−0")),
            ("x\n\n", None, [(1, None), (2, None)], ("+0", "−2")),
        ):
            with self.subTest(old=old, new=new):
                delta = self.display(old, new)
                self.assertEqual(self.editor.toPlainText(), delta)
                self.assertEqual([row.patch_labels for row in self.editor.rows[-2:]], last)
                self.assertEqual((self.reader.plus.text(), self.reader.minus.text()), totals)
                for tab, text in ((1, old), (2, new)):
                    self.tab(tab)
                    self.assertEqual(len(self.editor.rows), len(diff.source_lines(text or "")))
        common = "".join(f"{n}\n" for n in range(20))
        self.display("a\n" + common + "c\n", "b\n" + common + "d\n\n")
        self.assertEqual(len(self.reader.hunks), 2)
        self.assertEqual([r.patch_labels for r in self.editor.rows[-2:]], [("fin", 23), (None, "fin")])

    def test_escaped_plain_text_and_full_materials_never_reescaped(self):
        source = '<img src="local">\r\n\t\\t\u202e\x1b\u2028\n'
        full = "Criterio 1\n  | \\t\nCriterio 2\n  | <b>literal</b>\n"
        name = "carpeta/" * 24 + "cálculo.py"
        self.display(source, "sin salto", name, full)
        self.assertTrue(self.reader.path.text().endswith("cálculo.py"))
        self.assertEqual(self.reader.path.toolTip(), name)
        self.assertIn("Candidato sin salto final", self.reader.note.text())
        self.tab(1)
        self.assertEqual(self.editor.toPlainText(),
                         '<img src="local">⟦U+000D⟧\n⟦U+0009⟧\\t⟦U+202E⟧⟦U+001B⟧⟦U+2028⟧\n')
        self.assertIn("copian", self.reader.note.text())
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

    def test_search_and_copy_printable_code_even_next_to_escaped_controls(self):
        pattern = r'patron = r"\d{2}"'
        mixed = pattern + "\n\t" + r"\t\u202e" + "\u202e\u2066⟦U+202E⟧\n"
        self.display(pattern, mixed)
        self.addCleanup(self.app.clipboard().clear)
        for tab in (1, 2):
            self.tab(tab)
            QTest.keyClick(self.editor, Qt.Key_F, Qt.ControlModifier)
            QTest.keyClicks(self.reader.query, pattern)
            self.assertEqual(self.editor.textCursor().selectedText(), pattern)
            QTest.keyClick(self.reader.query, Qt.Key_Escape)
            QTest.keyClick(self.editor, Qt.Key_C, Qt.ControlModifier)
            self.assertEqual(self.app.clipboard().text(), pattern)
            self.assertEqual(self.app.clipboard().mimeData().formats(), ["text/plain"])
        self.editor.selectAll()
        self.editor.copy()
        self.assertEqual(self.app.clipboard().text(),
                         pattern + "\n⟦U+0009⟧" + r"\t\u202e" + "⟦U+202E⟧⟦U+2066⟧⟦U+27E6⟧U+202E⟧\n")

    def test_reveal_shows_evidence_and_highlights_the_physical_line_on_either_side(self):
        prefix = "primera\n" * 50 + "á" * 5000 + "😀\t"
        for side, tab in (("base", 1), ("candidato", 2)):
            text = prefix + "cita 😀\n"
            self.display(text if tab == 1 else None, text if tab == 2 else None)
            self.assertFalse(self.reader.reveal(side, 52, "cita"))
            self.assertFalse(self.reader.reveal(side, 1, "cita"))
            self.assertFalse(self.reader.reveal("base" if tab == 2 else "candidato", 1, "primera"))
            self.assertTrue(self.reader.reveal(side, 51, "cita 😀"))
            self.app.processEvents()
            self.assertTrue(self.editor.hasFocus())
            self.assertEqual(self.reader.tabs.currentIndex(), tab)
            self.assertEqual(self.editor.textCursor().selectedText(), "cita 😀")
            self.assertEqual(self.editor.textCursor().blockNumber(), 50)
            self.assertTrue(self.editor.viewport().rect().intersects(self.editor.cursorRect()))
            self.reader.set_theme(False)
            self.assertEqual([s.cursor.blockNumber() for s in self.editor.extraSelections()], [50])
            self.assertTrue(self.reader.reveal(side, 1, "primera"))
            self.assertEqual([s.cursor.blockNumber() for s in self.editor.extraSelections()], [0])
            self.tab(0)
            self.assertIsNone(self.editor.highlighted)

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
