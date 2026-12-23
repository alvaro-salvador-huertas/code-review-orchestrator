"""Lector de los materiales reconstruidos por CRO. Solo texto de presentación."""

from bisect import bisect_right
import re
from typing import NamedTuple

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import (
    QColor, QFont, QKeySequence, QPainter, QShortcut, QTextCursor, QTextDocument, QTextFormat,
)
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QSizePolicy,
    QTabBar, QTextEdit, QVBoxLayout, QWidget,
)

from ..diff_review.review_diff import _literal, source_lines
from .style import button, icon, label


class Row(NamedTuple):
    kind: str
    base: int | None = None
    candidate: int | None = None

    def physical(self, before, after):
        # El parche de archivos modificados conserva el fragmento tras el último LF.
        # Una fila de contexto puede ser virtual solo en uno de sus dos lados.
        return Row(self.kind, self.base if self.base and self.base <= before else None,
                   self.candidate if self.candidate and self.candidate <= after else None)

    @property
    def patch_labels(self):
        return ((self.base or "fin") if self.kind in (" ", "-") else None,
                (self.candidate or "fin") if self.kind in (" ", "+") else None)


def source_text(text):
    """Marcar controles sin alterar barras. Escapar también el inicio de una marca literal."""
    return "".join(c if c == "\n" or (c.isprintable() and c != "⟦") else f"⟦U+{ord(c):04X}⟧"
                   for c in text)


def patch_rows(patch):
    """Solo LF separa filas. Un +++ dentro de un bloque también es un alta."""
    base = candidate = 0
    for index, line in enumerate(patch.split("\n")):
        if index < 2:
            yield Row("file")
        elif match := re.fullmatch(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", line):
            base, candidate = map(int, match.groups())
            yield Row("hunk")
        elif line.startswith("\\"):
            yield Row("note")
        else:
            old, new = not line.startswith("+"), not line.startswith("-")
            yield Row(line[:1], base if old else None, candidate if new else None)
            base += old
            candidate += new


# Texto, fondo y coordenadas de cada tipo de fila.
_DARK = {
    "file": ("#b4bfd2", "#171d27", "#98a8c1"), "hunk": ("#a5c9ff", "#1a2c46", "#89b4ff"),
    "+": ("#a9f3d9", "#13302c", "#77dfb6"), "-": ("#ffc4c0", "#381f29", "#ff9f99"),
    "finding": ("#fff2c2", "#50401d", "#f6c77c"),
    " ": ("#f0f3f8", "#101319", "#8d9aad"),
}
_LIGHT = {
    "file": ("#465368", "#f7f9fc", "#58677e"), "hunk": ("#214e90", "#e7f0ff", "#245499"),
    "+": ("#10543c", "#e0f8ee", "#15704e"), "-": ("#79272d", "#ffe9e8", "#a13339"),
    "finding": ("#402c00", "#ffedb5", "#895006"),
    " ": ("#192334", "#ffffff", "#57657a"),
}


class Gutter(QWidget):
    """Coordenadas fuera de la selección de texto y del desplazamiento horizontal."""

    def paintEvent(self, event):
        editor = self.parent()
        painter = QPainter(self)
        painter.setFont(editor.font())
        painter.fillRect(event.rect(), QColor(editor.colors["file"][1]))
        block = editor.firstVisibleBlock()
        while block.isValid() and block.blockNumber() < len(editor.rows):
            top = round(editor.blockBoundingGeometry(block).translated(editor.contentOffset()).top())
            if top > event.rect().bottom():
                break
            row = editor.rows[block.blockNumber()]
            _, background, color = editor.colors.get(row.kind, editor.colors[" "])
            height = round(block.layout().boundingRect().height())
            if row.kind != " ":
                painter.fillRect(0, top, self.width(), height, QColor(background))
            if row.kind in ("+", "-"):
                painter.fillRect(0, top, 3, height, QColor(color))
            painter.setPen(QColor(color))
            labels = row.patch_labels if editor.patch else (row.base,)
            for col, number in enumerate(labels):
                if number is not None:
                    painter.drawText(col * editor.column, top, editor.column - 9, height,
                                     Qt.AlignRight | Qt.AlignVCenter, str(number))
            block = block.next()
        painter.setPen(QColor(editor.border))
        painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())


class Code(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.gutter = Gutter(self)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setTabChangesFocus(True)
        font = QFont("DejaVu Sans Mono")
        font.setStyleHint(QFont.Monospace)
        font.setPixelSize(15)
        self.setFont(font)
        self.document().setDocumentMargin(8)
        options = self.document().defaultTextOption()
        options.setTextDirection(Qt.LeftToRight)
        self.document().setDefaultTextOption(options)
        self._visible = None
        self.updateRequest.connect(self._decorate)

    def createMimeDataFromSelection(self):
        # Qt añade HTML y otros formatos por defecto. Copiar solo la representación visible.
        data = QMimeData()
        data.setText(self.textCursor().selectedText().replace("\u2029", "\n"))
        return data

    def set_theme(self, dark):
        self.colors = _DARK if dark else _LIGHT
        self.border = "#303847" if dark else "#d7dfea"
        foreground, background, _ = self.colors[" "]
        self.setStyleSheet(f"""
            QPlainTextEdit {{ background: {background}; color: {foreground};
                border: 1px solid {self.border}; padding: 0;
                selection-background-color: #3764a0; selection-color: white; }}
            QPlainTextEdit:focus {{ border-color: {"#89b4ff" if dark else "#3269be"}; }}
        """)
        self._visible = None
        self._decorate()

    def display(self, text, rows, patch):
        self.setExtraSelections([])
        self.rows = []
        self.patch = patch
        self.highlighted = None
        largest = max((max(r.base or 0, r.candidate or 0) for r in rows), default=0)
        self.column = self.fontMetrics().horizontalAdvance(str(max(largest, 99))) + 20
        self.setViewportMargins(self.column * (2 if patch else 1) if rows else 0, 0, 0, 0)
        self.gutter.setToolTip("Línea de base  ·  Línea del candidato" if patch else "Línea")
        self._fit_gutter()
        self.setPlainText(text)
        self.rows = rows
        self._visible = None
        self._decorate()

    def highlight(self, index):
        self.highlighted = index
        self._visible = None
        self._decorate()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_gutter()

    def _fit_gutter(self):
        self.gutter.setGeometry(self.frameWidth(), self.viewport().y(),
                                self.viewportMargins().left(), self.viewport().height())

    def _decorate(self):
        # El coste por desplazamiento depende de las filas visibles, no del archivo.
        self.gutter.update()
        start = self.firstVisibleBlock().blockNumber()
        stop = min(len(self.rows), start + self.viewport().height() // self.fontMetrics().height() + 3)
        if (start, stop) == self._visible:
            return
        self._visible = (start, stop)
        selections = []
        for i in range(start, stop):
            kind = "finding" if i == self.highlighted else self.rows[i].kind
            if kind not in self.colors or kind == " ":
                continue
            foreground, background, _ = self.colors[kind]
            selection = QTextEdit.ExtraSelection()
            selection.cursor = QTextCursor(self.document().findBlockByNumber(i))
            selection.format.setProperty(QTextFormat.FullWidthSelection, True)
            selection.format.setForeground(QColor(foreground))
            selection.format.setBackground(QColor(background))
            selections.append(selection)
        self.setExtraSelections(selections)


class PathLabel(QLabel):
    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setProperty("kind", "strong")
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def set_path(self, path):
        self.setAccessibleName(path)
        self.setToolTip(path if "<" not in path else "")
        self._fit()

    def resizeEvent(self, event):
        self._fit()

    def _fit(self):
        self.setText(self.fontMetrics().elidedText(self.accessibleName(), Qt.ElideLeft, self.width()))


class Reader(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._buttons = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QHBoxLayout()
        header.setContentsMargins(8, 2, 4, 2)
        header.setSpacing(6)
        self.file_icon = QLabel()
        self.path = PathLabel()
        self.plus = label("", "good", "strong")
        self.minus = label("", "bad", "strong")
        self.counter = label("", "soft")
        header.addWidget(self.file_icon)
        header.addWidget(self.path, 1)
        header.addWidget(self.plus)
        header.addWidget(self.minus)
        header.addSpacing(10)
        header.addWidget(self.counter)
        self.previous = self._button(header, "up", "Cambio anterior", lambda: self._jump(-1))
        self.next = self._button(header, "down", "Cambio siguiente", lambda: self._jump(1))
        self._button(header, "search", "Buscar (Ctrl+F)", self._open_search)
        layout.addLayout(header)

        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        for tab in ("Parche", "Antes", "Después", "Materiales completos"):
            self.tabs.addTab(tab)
        layout.addWidget(self.tabs)

        self.search = QWidget()
        bar = QHBoxLayout(self.search)
        bar.setContentsMargins(4, 4, 4, 6)
        self.query = QLineEdit()
        self.query.setAccessibleName("Buscar en esta pestaña")
        self.query.setPlaceholderText("Buscar en esta pestaña")
        bar.addWidget(self.query, 1)
        self.result = QLabel()
        bar.addWidget(self.result)
        self.back = self._button(bar, "up", "Coincidencia anterior (Mayús+Intro)", lambda: self._find(True))
        self.forward = self._button(bar, "down", "Coincidencia siguiente (Intro)", self._find)
        self._button(bar, "x", "Cerrar búsqueda (Esc)", self._close_search)
        layout.addWidget(self.search)
        self.editor = Code()
        layout.addWidget(self.editor, 1)
        self.note = label("", "soft", wrap=True)
        self.note.setMargin(4)
        layout.addWidget(self.note)

        self.tabs.currentChanged.connect(self._render)
        self.query.textChanged.connect(self._restart_search)
        self.query.returnPressed.connect(self._find)
        self.editor.verticalScrollBar().valueChanged.connect(self._position)
        for key, action in (("Ctrl+F", self._open_search), ("Esc", self._close_search),
                            ("F3", self._find), ("Shift+F3", lambda: self._find(True)),
                            ("Shift+Return", lambda: self._find(True))):
            shortcut = QShortcut(QKeySequence(key), self)
            if key != "Ctrl+F":
                shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)
        self.set_theme(True)
        self.clear()

    def _button(self, layout, name, tip, action):
        control = button("", lambda: action(), name, "ghost", tip)
        control.setFixedSize(32, 32)
        self._buttons[control] = name
        layout.addWidget(control)
        return control

    def set_theme(self, dark):
        self.editor.set_theme(dark)
        for button, name in self._buttons.items():
            button.setIcon(icon(name, dark))
        self.file_icon.setPixmap(icon("file", dark).pixmap(18, 18))

    def clear(self):
        self.file = None
        self.full_text = ""
        self.hunks = []
        self.search.hide()
        self.query.setText("")
        self.path.set_path("")
        self._show_patch()

    def show_file(self, file: dict, full_text: str):
        self.file, self.full_text = file, full_text
        self.path.set_path(_literal(file["archivo"]))
        self._show_patch()

    def reveal(self, side: str, line: int, evidence: str) -> bool:
        """Mostrar la línea física y seleccionar la cita validada en la versión activa."""
        if not self.file or side not in ("base", "candidato") or not self.file[side]:
            return False
        lines = source_lines(self.file[side]["texto"])
        if type(line) is not int or not 1 <= line <= len(lines) or not evidence:
            return False
        column = lines[line - 1].find(evidence)
        if column < 0:
            return False

        self._close_search()
        self.tabs.setCurrentIndex(1 if side == "base" else 2)
        block = self.editor.document().findBlockByNumber(line - 1)
        # QTextCursor usa unidades UTF-16. Calcularlas tras representar los controles.
        prefix = source_text(lines[line - 1][:column])
        start = block.position() + len(prefix.encode("utf-16-le")) // 2
        stop = start + len(source_text(evidence).encode("utf-16-le")) // 2
        cursor = QTextCursor(block)
        cursor.setPosition(start)
        cursor.setPosition(stop, QTextCursor.KeepAnchor)
        self.editor.setTextCursor(cursor)
        self.editor.centerCursor()
        self.editor.ensureCursorVisible()
        self.editor.highlight(line - 1)
        return True

    def _show_patch(self):
        if self.tabs.currentIndex():
            self.tabs.setCurrentIndex(0)
        else:
            self._render()

    def _render(self):
        tab = self.tabs.currentIndex()
        patch = tab == 0 and self.file is not None
        rows, notes = [], []
        text = placeholder = ""
        if self.file and tab == 3:
            text = self.full_text  # preview_text ya aplica los escapes de CRO.
            if "\\" in text:
                notes.append("Texto con escapes. Se copia tal como se muestra.")
        elif self.file:
            for index, (key, title) in enumerate((("base", "Base"), ("candidato", "Candidato")), 1):
                if tab and tab != index:
                    continue
                source = self.file[key]
                if source is None:
                    placeholder = f"{title} · Archivo ausente"
                elif not source["texto"]:
                    notes.append(f"{title} · Archivo vacío (0 bytes)")
                elif not source["texto"].endswith("\n"):
                    notes.append(f"{title} sin salto final")
                if tab and source:
                    text = source_text(source["texto"])
                    rows = [Row(" ", i) for i, _ in enumerate(source_lines(source["texto"]), 1)]
                    if text != source["texto"]:
                        notes.append("Los caracteres especiales se muestran y copian como ⟦U+…⟧.")
            if patch:
                delta = self.file["diff"]
                counts = [len(source_lines(self.file[key]["texto"])) if self.file[key] else 0
                          for key in ("base", "candidato")]
                rows = [row.physical(*counts) for row in patch_rows(delta)]
                if any("fin" in row.patch_labels for row in rows):
                    notes.append("«fin» indica el final del archivo y no cuenta como línea.")
                text = "\n".join(map(_literal, delta.split("\n")))
                if text != delta:
                    notes.append("Parche con escapes. Se copia tal como se muestra.")
                placeholder = ""
        self.hunks = [i for i, row in enumerate(rows) if row.kind == "hunk"]
        self.plus.setText(f"+{sum(r.candidate is not None and r.base is None for r in rows)}")
        self.minus.setText(f"−{sum(r.base is not None and r.candidate is None for r in rows)}")
        self.plus.setVisible(patch)
        self.minus.setVisible(patch)
        for button in (self.previous, self.next):
            button.setEnabled(len(self.hunks) > 1)
            button.setVisible(len(self.hunks) > 1)
        self.counter.setVisible(patch)
        self.editor.setCenterOnScroll(len(self.hunks) > 1)
        self.editor.setPlaceholderText(placeholder)
        self.editor.setAccessibleName(self.tabs.tabText(tab))
        self.editor.display(text, rows, patch)
        self.note.setText("   ·   ".join(notes))
        self.note.setVisible(bool(notes))
        self._position()
        self._find()

    def _position(self):
        top = self.editor.firstVisibleBlock().blockNumber()
        self.index = max(0, bisect_right(self.hunks, top) - 1)
        count = len(self.hunks)
        self.counter.setText(f"Bloque {self.index + 1} de {count}" if count > 1 else ("1 bloque" if count else "Sin bloques"))

    def _jump(self, delta):
        target = self.hunks[(self.index + delta) % len(self.hunks)]
        self.editor.setTextCursor(QTextCursor(self.editor.document().findBlockByNumber(target)))
        self.editor.verticalScrollBar().setValue(target)

    def _open_search(self):
        self.search.show()
        self.query.setFocus()
        self.query.selectAll()

    def _close_search(self):
        self.search.hide()
        self.query.setText("")
        self.editor.setFocus()

    def _restart_search(self):
        # Al cerrar la búsqueda con Esc la coincidencia sigue lista para copiar.
        if self.query.text():
            cursor = self.editor.textCursor()
            cursor.setPosition(cursor.selectionStart())
            self.editor.setTextCursor(cursor)
        self._find()

    def _find(self, backward=False):
        query = self.query.text()
        self.result.clear()
        found = False
        if query:
            flags = QTextDocument.FindBackward if backward else QTextDocument.FindFlags()
            doc = self.editor.document()
            cursor = doc.find(query, self.editor.textCursor(), flags)
            if cursor.isNull():
                cursor = doc.find(query, doc.characterCount() - 1 if backward else 0, flags)
            found = not cursor.isNull()
            if found:
                self.editor.setTextCursor(cursor)
                self.editor.ensureCursorVisible()
            else:
                self.result.setText("Sin resultados")
        self.back.setEnabled(found)
        self.forward.setEnabled(found)
