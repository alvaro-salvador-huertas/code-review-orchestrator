"""Confirmación por intento y lectura de resultados. Datos externos siempre en texto plano."""

from pathlib import Path

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QLabel, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QWidget,
)

from ..diff_review.guided import REASONS
from . import review, style
from .reader import source_text
from .session import display
from .style import button, label
from .widgets import column, frame, row


def options(values):
    if values and set(values.values()) == {"no fijado por el lanzador"}:
        return "modelo, proveedor y esfuerzo según Codex CLI"
    return " · ".join(f"{key}: {display(str(value))}" for key, value in values.items()
                      if value is not None)


def scope_text(attempt):
    source = attempt.session
    lines = [display(str(source.repo)), f"Base       {source.base}", f"Candidato  {source.candidate}",
             "", "Criterio", attempt.criterion, "", "Versiones completas y parche"]
    lines.extend(f"{i}. {display(path)}" for i, path in enumerate(attempt.paths, 1))
    missing = [display(f["ruta"]) for f in source.scope["elegibles_por_metadatos"]
               if f["ruta"] not in attempt.paths]
    excluded = source.scope["excluidas"]
    lines.extend(["", f"Elegibles sin seleccionar ({len(missing)})", *missing,
                  f"Excluidos ({len(excluded)})"])
    for entry in excluded:
        path = display(entry["ruta"]) if entry["ruta"] is not None else "hex: " + entry["ruta_bytes_hex"]
        lines.append(f"{path}  ·  {REASONS[entry['motivo']]}")
    return "\n".join(lines)


class Consent(QDialog):
    """Una ventana nueva por intento. Intro nunca equivale a autorizar."""

    def __init__(self, parent, attempt):
        super().__init__(parent)
        self.attempt = attempt
        self.setWindowTitle("Autorización de una revisión")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(690, min(675, self.screen().availableGeometry().height() - 64))
        box = column(self, (24, 18, 24, 18), 10)
        box.addWidget(label("¿Compartir esta selección con Codex?", kind="title"))
        box.addWidget(label("Codex CLI usará el proveedor configurado. Recibirá las versiones completas "
                            "seleccionadas, el parche, tu criterio, las instrucciones y el esquema de respuesta. "
                            "Solo se revisará esta selección.", wrap=True))
        self.checked = None
        self.expired = False
        self.approved = False
        self.authorized_executable = None
        self.pending = False
        self.git = label("Comprobando Git…", "soft", wrap=True)
        box.addWidget(self.git)
        self.selection = QPlainTextEdit()
        self.selection.setObjectName("scope")
        self.selection.setAccessibleName("Proyecto, comparación fijada y alcance del envío")
        self.selection.setReadOnly(True)
        self.selection.setTabChangesFocus(True)
        self.selection.setPlainText(scope_text(attempt))
        box.addWidget(self.selection, 1)
        self.executable = review.locate(attempt.session.repo)
        self.path = label(tone="soft", kind="small", wrap=True)
        self.path.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        chooser = row()
        chooser.addWidget(self.path, 1)
        self.browse_btn = button("Localizar Codex", self.browse, "folder")
        chooser.addWidget(self.browse_btn)
        box.addLayout(chooser)
        box.addWidget(label("Configuración solicitada · " + (options(attempt.requested) or
                            "valores predeterminados del CLI"), "soft", "small", True))
        box.addWidget(label("Comprueba los datos privados. El envío puede consumir cuota o generar un coste. "
                            "CRO conservará un registro privado con las fuentes en tu carpeta personal.",
                            "warn", wrap=True))
        actions = row()
        self.cancel = button("Cancelar y volver a la vista", self.reject)
        actions.addWidget(self.cancel)
        actions.addStretch()
        self.send = button("Autorizar y enviar una vez", self.verify, "right", "primary")
        actions.addWidget(self.send)
        box.addLayout(actions)
        self.refresh()
        for control in self.findChildren(QPushButton):
            control.setAutoDefault(False)
            control.setDefault(False)
        style.theme(self, parent.dark)
        self.cancel.setFocus()

    def event(self, event):
        if event.type() == QEvent.WindowActivate and getattr(self, "checked", None) is not None:
            self.parent().refresh_git()
        return super().event(event)

    def verify(self):
        if not self.expired and self.checked is not None and not self.pending and self.executable:
            self.authorized_executable = self.executable
            self.pending = True
            self.refresh()
            self.parent().refresh_git()

    def observed(self, state, *, superseded=False):
        changed = self.checked is not None and self.checked != state
        # Un sondeo anterior al clic puede invalidar, nunca autorizar.
        if superseded and not changed:
            return
        if changed or (self.pending and self.executable != self.authorized_executable):
            self.expired = True
            self.cancel.setText("Volver a la vista")
            self.cancel.setFocus()
        if self.pending and not self.expired:
            self.approved = True
            self.accept()
            return
        self.pending = False
        self.authorized_executable = None
        self.checked = state
        view = self.attempt.session
        message, tone = state.describe(view.candidate, view.branch)
        prefix = ("Autorización anulada por un cambio. No se ha enviado nada. "
                  "Vuelve a la vista y solicita de nuevo la revisión.\nComparación fijada"
                  if self.expired else "Se enviará la comparación fijada")
        self.git.setText(f"{prefix} {view.base[:10]} → {view.candidate[:10]}. {message}")
        style.set_tone(self.git, "warn" if self.expired else tone)
        self.refresh()

    def refresh(self):
        self.path.setText("Ejecutable · " + display(str(self.executable)) if self.executable else
                          "No se encontró un Codex CLI de confianza. Instálalo y configúralo aparte o "
                          "elige su ejecutable fuera del proyecto.")
        active = not self.pending and not self.expired
        self.browse_btn.setEnabled(active)
        self.send.setEnabled(active and bool(self.executable) and self.checked is not None)
        self.send.setText("Comprobando Git…" if self.pending else "Autorizar y enviar una vez")

    def browse(self):
        if self.pending or self.expired:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Elige tu instalación de Codex CLI",
                                              str(Path.home()), "Codex CLI (codex)",
                                              options=QFileDialog.DontResolveSymlinks)
        if path:
            self.executable = review.locate(self.attempt.session.repo, Path(path))
            self.refresh()
        self.cancel.setFocus()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            event.accept()
        else:
            super().keyPressEvent(event)


class Paragraph(QLabel):
    """También las citas sin espacios deben caber junto al botón de salto."""

    flags = Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap | Qt.TextWrapAnywhere

    def __init__(self, text, tone="ink", kind="body"):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setProperty("tone", tone)
        self.setProperty("kind", kind)
        self.setText(text)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)

    def minimumSizeHint(self):
        return QSize(1, self.fontMetrics().height())

    def sizeHint(self):
        return self.minimumSizeHint()

    def heightForWidth(self, width):
        return self.fontMetrics().boundingRect(QRect(0, 0, max(1, width), 0),
                                               self.flags, self.text()).height() + 2

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(self.palette().windowText().color())
        painter.drawText(self.rect(), self.flags, self.text())


class Report(QWidget):
    jump = Signal(dict)
    back = Signal()
    warning = Signal(str)

    def __init__(self):
        super().__init__()
        box = column(self, gap=0)
        head = frame("header")
        top = row(head, (18, 8, 18, 8))
        self.heading = label(kind="strong", wrap=True)
        top.addWidget(self.heading, 1)
        self.back_btn = button("Volver al parche", self.back.emit, "left")
        top.addWidget(self.back_btn)
        box.addWidget(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        box.addWidget(self.scroll, 1)
        self.outcome = None

    def clear(self):
        self.outcome = None
        self.heading.clear()
        if self.scroll.widget():
            self.scroll.takeWidget().deleteLater()

    def show_result(self, outcome, demo, dark):
        self.clear()
        self.outcome = outcome
        page = frame("canvas")
        area = column(page, (20, 16, 20, 18), 12)
        self.scroll.setWidget(page)
        states = {"available": "Informe disponible", "technical": "Fallo técnico",
                  "timeout": "Tiempo agotado", "rejected": "Entrada rechazada",
                  "interrupted": "Revisión interrumpida"}
        self.heading.setText("Ejemplo simulado · sin IA · sin envío" if demo else states[outcome.status])
        available = outcome.status == "available"
        if available:
            total = len(outcome.findings)
            title = ("Sin hallazgos" if not total else "1 hallazgo" if total == 1 else f"{total} hallazgos")
            area.addWidget(label(title, kind="title"))
            area.addWidget(Paragraph(display(outcome.summary)))
            for finding in outcome.findings:
                area.addWidget(self.card(finding))
            area.addWidget(label("Decisión humana pendiente. No se ejecutaron pruebas. "
                                 "La ausencia de hallazgos no aprueba el cambio.", "warn", wrap=True))
        if outcome.message and not demo:
            area.addWidget(label(display(outcome.message), "soft" if available else "warn", wrap=True))
        if not demo:
            if outcome.record:
                area.addWidget(Paragraph("Registro privado con fuentes completas · " +
                                     display(str(outcome.record)), "soft", "small"))
                area.addWidget(button("Abrir carpeta del registro", self.open_record, "folder"),
                               alignment=Qt.AlignLeft)
            details = ("Solicitada · " + (options(outcome.requested) or "predeterminada") +
                       "\nOpciones enviadas · " + (" ".join(map(display, outcome.sent)) or "ninguna acreditada") +
                       "\nEfectiva · " + (options(outcome.effective) or "sin evidencia"))
            area.addWidget(Paragraph(details, "soft", "small"))
        area.addStretch()
        style.theme(self, dark)
        self.scroll.verticalScrollBar().setValue(0)
        self.back_btn.setFocus()

    def card(self, finding):
        panel = frame("card")
        body = column(panel, (16, 12, 16, 16), 8)
        side = "Antes" if finding["lado"] == "base" else "Después"
        link = button(f"{side} · Línea {finding['linea']}", lambda: self.jump.emit(finding), "right")
        link.setAccessibleName(f"{link.text()} en {display(finding['archivo'])}")
        location = row()
        location.addWidget(Paragraph(display(finding["archivo"]), "blue", "strong"), 1)
        location.addWidget(link)
        body.addLayout(location)
        body.addWidget(Paragraph(source_text(finding["evidencia"]), "good", "code"))
        for field in ("impacto", "comprobacion"):
            body.addWidget(label("Impacto" if field == "impacto" else "Cómo comprobarlo", "soft", "small"))
            body.addWidget(Paragraph(display(finding[field])))
        return panel

    def open_record(self):
        if self.outcome and self.outcome.record:
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.outcome.record))):
                self.warning.emit("Abre el directorio indicado desde el explorador de archivos.")
