"""Pregunta de una línea con diagnóstico sobre el documento sin normalizar."""

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QDialog, QPlainTextEdit

from ..diff_review.question import diagnose
from . import style
from .style import button, label
from .widgets import column, row


class Question(QPlainTextEdit):
    def insertFromMimeData(self, source):
        # La conversión a QString consume una marca UTF-8 inicial. Si aún
        # figura en el MIME, mantenerla como carácter inspeccionable.
        raw = bytes(source.data("text/plain"))
        if raw.startswith(b"\xef\xbb\xbf"):
            try:
                text = raw.decode("utf-8")
            except UnicodeError:
                return super().insertFromMimeData(source)
            cursor = self.textCursor()
            cursor.beginEditBlock()
            start = cursor.selectionStart()
            cursor.insertText(" " + text)
            stop = cursor.position()
            cursor.setPosition(start)
            cursor.deleteChar()
            cursor.setPosition(stop - 1)
            cursor.endEditBlock()
            self.setTextCursor(cursor)
        else:
            super().insertFromMimeData(source)

    def locate(self):
        text = self.document().toRawText()
        problems = diagnose(text).positions
        if not problems:
            return
        cursor = self.textCursor()
        offset = len(cursor.selectedText()) if cursor.hasSelection() else 0
        # Repetir la acción recorre los errores de izquierda a derecha.
        start = problems[0]
        if offset == 1 and not cursor.selectedText().isprintable():
            current = len(text.encode("utf-16-le", "surrogatepass")[:2 * cursor.selectionEnd()]
                          .decode("utf-16-le", "surrogatepass"))
            start = next((p for p in problems if p > current), start)
        left = len(text[:start - 1].encode("utf-16-le", "surrogatepass")) // 2
        cursor.setPosition(left)
        cursor.setPosition(left + (2 if ord(text[start - 1]) > 0xffff else 1), QTextCursor.KeepAnchor)
        self.setTextCursor(cursor)
        self.setFocus()
        self.ensureCursorVisible()

    def correct(self, window):
        text = self.document().toRawText()
        result = diagnose(text)
        if result.proposal is None or self.isReadOnly():
            return
        serial = window.serial
        dialog = QDialog(window)
        dialog.setWindowTitle("Revisar la corrección")
        dialog.resize(560, 390)
        box = column(dialog, (20, 18, 20, 18), 10)
        box.addWidget(label("Cambiar por espacios normales", kind="title"))
        box.addWidget(label("Cada marca indica un carácter incompatible. Comprueba los espacios "
                            "entre palabras antes de aplicar el cambio.", "soft", wrap=True))
        marked = "".join(c if c.isprintable() else f"⟦U+{ord(c):04X}⟧" for c in text)
        for title, body in (("Pregunta original", marked), ("Propuesta", result.proposal)):
            box.addWidget(label(title, kind="strong"))
            view = QPlainTextEdit()
            view.setObjectName("scope")
            view.setAccessibleName(title)
            view.setReadOnly(True)
            view.setTabChangesFocus(True)
            view.setPlainText(body)
            box.addWidget(view, 1)
        actions = row()
        cancel = button("Cancelar", dialog.reject)
        actions.addWidget(cancel)
        actions.addStretch()
        apply = button("Aplicar corrección", dialog.accept, role="primary")
        apply.setAutoDefault(False)
        actions.addWidget(apply)
        box.addLayout(actions)
        style.theme(dialog, window.dark)
        cancel.setFocus()
        accepted = dialog.exec() == QDialog.Accepted
        dialog.deleteLater()
        if not accepted or serial != window.serial or text != self.document().toRawText():
            return
        # Cada sustitución ocupa una unidad UTF-16. Un único Ctrl+Z revierte el bloque.
        cursor = self.textCursor()
        anchor, position = cursor.anchor(), cursor.position()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.Document)
        cursor.insertText(result.proposal)
        cursor.endEditBlock()
        cursor.setPosition(anchor)
        cursor.setPosition(position, QTextCursor.KeepAnchor)
        self.setTextCursor(cursor)
        self.setFocus()
