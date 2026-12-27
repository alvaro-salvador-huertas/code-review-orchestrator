"""Pregunta de una línea con diagnóstico sobre el documento sin normalizar."""

from email.message import Message

from PySide6.QtCore import Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QDialog, QPlainTextEdit

from ..diff_review.question import diagnose
from . import style
from .style import button, label
from .widgets import column, row


def plain_formats(source):
    for fmt in source.formats():
        if fmt.partition(";")[0].strip().lower() == "text/plain":
            yield fmt


def plain_text(source):
    """No dejar que la conversión a QString consuma una marca de los bytes."""
    result = ""
    for fmt in plain_formats(source):
        header = Message()
        header["Content-Type"] = fmt
        params = header.get_params()[1:]
        names = [v for k, v in params if k == "charset"]
        if len(names) > 1 or (names and not isinstance(names[0], str)):
            raise ValueError
        # QMimeData expone el texto Unicode sin charset como bytes UTF-8.
        charset = names[0].strip().lower() if names else "utf-8"
        if charset not in ("utf-8", "utf8", "us-ascii", "iso-8859-1"):
            raise ValueError
        text = bytes(source.data(fmt)).decode(charset)
        if not text or text == result:
            continue
        if not result or text == "\ufeff" + result:
            result = text
        elif result != "\ufeff" + text:
            raise ValueError
    return result


def problems(text):
    """Recorrido lineal sin guardar una lista de posiciones por cada carácter."""
    offset = 0
    number = 0
    for position, char in enumerate(text, 1):
        end = offset + (2 if ord(char) > 0xffff else 1)
        if not char.isprintable():
            number += 1
            yield number, position, offset, end
        offset = end


class Question(QPlainTextEdit):
    located = Signal(str)
    paste_failed = Signal(str)

    def __init__(self):
        super().__init__()
        self.textChanged.connect(self.reset_location)
        self.reset_location()

    def reset_location(self):
        self._problems = None

    def canInsertFromMimeData(self, source):
        return not self.isReadOnly() and any(plain_formats(source))

    def insertFromMimeData(self, source):
        if not self.canInsertFromMimeData(source):
            return
        try:
            text = plain_text(source)
        except ValueError:
            self.paste_failed.emit("No se pudo interpretar el texto sin alterarlo. "
                                   "Copia la pregunta como texto plano UTF-8.")
            return
        if not text:
            return
        cursor = self.textCursor()
        cursor.beginEditBlock()
        if text.startswith("\ufeff"):
            # Proteger la marca al pasar de Python a Qt. Seleccionar solo
            # el espacio auxiliar, incluso junto a caracteres combinados.
            start = cursor.selectionStart()
            cursor.insertText(" " + text)
            stop = cursor.position()
            cursor.setPosition(start)
            cursor.setPosition(start + 1, QTextCursor.KeepAnchor)
            cursor.removeSelectedText()
            cursor.setPosition(stop - 1)
        else:
            cursor.insertText(text)
        cursor.endEditBlock()
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def locate(self):
        if self._problems is None:
            text = self.document().toRawText()
            diagnosis = diagnose(text)
            if not diagnosis.count:
                return
            self._problems = (text, diagnosis, problems(text))
        text, diagnosis, iterator = self._problems
        number, position, start, end = next(iterator)
        if number == diagnosis.count:
            self.reset_location()
        cursor = self.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        self.setTextCursor(cursor)
        self.setFocus()
        self.ensureCursorVisible()
        self.located.emit(diagnosis.explanation(text, problem=(number, position)))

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
