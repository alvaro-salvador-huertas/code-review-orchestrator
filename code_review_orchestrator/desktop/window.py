"""Inspección y revisión autorizada. Solo el hilo de la ventana manipula widgets."""

from functools import partial
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QTimer, QRunnable, QSize, Qt, QThreadPool, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QMainWindow, QSizePolicy, QSplitter,
    QStackedWidget, QWidget,
)

from . import VERSION, git_state, review, session, style
from ..diff_review.question import diagnose
from .question import Question
from .report import Consent, Report
from .reader import Reader
from .style import button, icon, label
from .widgets import Files, Welcome, column, frame, row


class Completion(QObject):
    done = Signal(int, object, str)


class Job(QRunnable):
    def __init__(self, serial, operation):
        super().__init__()
        self.serial = serial
        self.operation = operation
        self.signal = Completion()

    def run(self):
        try:
            value = self.operation()
        except Exception as exc:
            self.signal.done.emit(self.serial, None, session.error_message(exc))
        else:
            self.signal.done.emit(self.serial, value, "")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Code Review Orchestrator")
        self.setWindowIcon(QIcon(str(Path(__file__).with_name("mark.png"))))
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.serial = 0
        self.replacement = None
        self.checking = self.recheck = False
        self.git = None
        self.poll = QTimer(self, timeout=self.poll_git, interval=30000)
        self.focus_timer = QTimer(self, timeout=self.refresh_git, singleShot=True, interval=300)
        self.busy = ""
        self.source = self.validated = self.saved = self.consent = None
        self.dark = True
        self.setMinimumSize(820, 550)
        screen = self.screen().availableGeometry()
        self.resize(min(1340, screen.width() - 24), min(860, screen.height() - 48))

        canvas = QWidget()
        self.setCentralWidget(canvas)
        layout = column(canvas, gap=0)
        layout.addWidget(self.header())
        self.notice = frame("foot")
        line = row(self.notice, (18, 8, 18, 8))
        self.message = label("", "bad", wrap=True)
        line.addWidget(self.message, 1)
        self.retry_btn = button("Elegir otra carpeta", self.recover, "folder")
        self.retry_btn.hide()
        line.addWidget(self.retry_btn)
        self.dismiss = button("", self.notice.hide, "x", "ghost", "Cerrar aviso")
        line.addWidget(self.dismiss)
        layout.addWidget(self.notice)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self.welcome = Welcome(self.choose, self.reopen, lambda: self.start("demo", session.demo),
                               lambda: self.start("demo", session.checkout_demo))
        self.pages.addWidget(self.welcome)
        self.pages.addWidget(self.workspace())
        self.set_theme()
        self.home()
        for key, action in (("Ctrl+O", self.choose), ("Ctrl+Shift+O", self.reopen),
                            ("Ctrl+Return", self.prepare), ("Ctrl+S", self.save)):
            QShortcut(QKeySequence(key), self, activated=action)

    def header(self):
        header = frame("header")
        line = row(header, (16, 8, 16, 8), 10)
        self.brand = button(" Code Review Orchestrator", self.return_home, role="ghost", tip="Volver al inicio")
        self.brand.setIcon(self.windowIcon())
        self.brand.setMinimumWidth(42)
        self.brand.setIconSize(QSize(30, 30))
        self.brand.setAccessibleName("Inicio de Code Review Orchestrator")
        line.addWidget(self.brand)
        line.addWidget(label(VERSION, "soft", "small"))
        line.addStretch()
        self.choose_btn = button("Elegir repositorio", self.choose, "folder", "ghost", "Elegir repositorio (Ctrl+O)")
        self.open_btn = button("Abrir vista", self.reopen, "file", "ghost", "Abrir vista guardada (Ctrl+Mayús+O)")
        line.addWidget(self.choose_btn)
        line.addWidget(self.open_btn)
        self.lock = label()
        line.addWidget(self.lock)
        self.phase = label("Inspección local", "soft", "small")
        line.addWidget(self.phase)
        self.switch = button("", self.change_theme, role="ghost")
        line.addWidget(self.switch)
        return header

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.brand.setText(" Code Review Orchestrator" if self.width() >= 980 else " Inicio")
        compact = self.height() < 660
        self.question.setFixedHeight(56 if compact else 78)
        self.question_area.setSpacing(5 if compact else 10)
        self.question_area.setContentsMargins(16, 6 if compact else 14, 16, 6 if compact else 16)

    def change_theme(self):
        self.dark = not self.dark
        self.set_theme()

    def set_theme(self):
        self.switch.setProperty("glyph", "sun" if self.dark else "moon")
        self.switch.setToolTip("Usar tema claro" if self.dark else "Usar tema oscuro")
        self.switch.setAccessibleName(self.switch.toolTip())
        self.step.setPixmap(icon("diff", self.dark, "blue").pixmap(42, 42))
        self.lock.setPixmap(icon("lock", self.dark, "soft").pixmap(17, 17))
        self.welcome.dark = self.dark
        self.files.dark = self.dark
        self.files.viewport().update()
        style.theme(self, self.dark)
        style.theme(self.report, self.dark)
        self.reader.set_theme(self.dark)

    def workspace(self):
        page = QWidget()
        layout = column(page, gap=0)
        identity = frame("header")
        line = row(identity, (22, 8, 20, 8), 14)
        self.name = label(kind="strong")
        self.name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        line.addWidget(self.name, 1)
        self.origin = label(tone="soft", kind="small", wrap=True)
        self.origin.setMinimumWidth(160)
        line.addWidget(self.origin)
        self.pair = button("", self.details, "branch", "oid", "Consultar identificadores Git completos")
        line.addWidget(self.pair)
        layout.addWidget(identity)
        self.git_bar = frame("header")
        git_line = row(self.git_bar, (22, 3, 18, 3))
        self.git_note = label("", "soft", "small", True)
        git_line.addWidget(self.git_note, 1)
        self.check_btn = button("Comprobar Git", self.refresh_git, role="ghost")
        self.latest_btn = button("Actualizar comparación", self.update_comparison, "branch")
        git_line.addWidget(self.check_btn)
        git_line.addWidget(self.latest_btn)
        layout.addWidget(self.git_bar)
        self.split = QSplitter()
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(self.sidebar())

        main = QWidget()
        area = column(main, gap=0)
        self.stack = QStackedWidget()
        self.stack.setMinimumWidth(420)
        self.stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        area.addWidget(self.stack, 1)
        guide = QWidget()
        hint = column(guide, (32, 12, 32, 12), 14)
        hint.addStretch()
        self.step = label()
        hint.addWidget(self.step, alignment=Qt.AlignHCenter)
        self.badge = label("", "blue", "tag")
        hint.addWidget(self.badge, alignment=Qt.AlignHCenter)
        self.title = label(kind="title", wrap=True)
        self.description = label(tone="soft", wrap=True)
        for text in (self.title, self.description):
            text.setAlignment(Qt.AlignCenter)
            hint.addWidget(text)
        self.rechoose = button("Elegir otro repositorio", self.choose_or_retry, "folder", "primary")
        hint.addWidget(self.rechoose, alignment=Qt.AlignHCenter)
        hint.addStretch()
        self.stack.addWidget(guide)
        self.reader = Reader()
        self.stack.addWidget(self.reader)
        self.report = Report()
        self.report.back.connect(self.back)
        self.report.jump.connect(self.jump)
        self.report.warning.connect(self.alert)
        self.stack.addWidget(self.report)
        self.stack.currentChanged.connect(self.update_result_button)
        self.foot = frame("foot")
        bar = row(self.foot, (16, 10, 16, 10), 12)
        self.status = label("", "blue", "strong", True)
        self.context = label("", "warn", "small", True)
        self.status.setMinimumWidth(185)
        bar.addWidget(self.status)
        bar.addWidget(self.context, 1)
        area.addWidget(self.foot)
        self.split.addWidget(main)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([346, 950])
        layout.addWidget(self.split, 1)
        return page

    def sidebar(self):
        side = frame("panel")
        side.setMinimumWidth(300)
        layout = column(side, gap=0)
        header = row(margins=(18, 16, 18, 4))
        self.total = label(kind="strong")
        self.count = label(tone="blue", kind="small")
        header.addWidget(self.total, 1)
        header.addWidget(self.count)
        layout.addLayout(header)
        self.files = Files()
        self.files.setMinimumHeight(78)
        self.files.edited.connect(self.edited)
        self.files.limit.connect(lambda: self.alert("Puedes elegir hasta tres archivos. Desmarca uno para cambiarlo."))
        self.files.currentItemChanged.connect(self.navigate)
        layout.addWidget(self.files, 1)
        lower = frame("foot")
        self.question_area = area = column(lower, (16, 14, 16, 16), 10)
        line = row()
        self.prompt = label("¿Qué quieres comprobar?", kind="strong")
        self.counter = label("", "soft", "small")
        line.addWidget(self.prompt, 1)
        line.addWidget(self.counter)
        area.addLayout(line)
        self.question = Question()
        self.question.setObjectName("question")
        self.question.setTabChangesFocus(True)
        self.question.setAccessibleName("Pregunta de revisión")
        self.question.setPlaceholderText("¿Se sigue aplicando el descuento al total?")
        self.question.setFixedHeight(78)
        self.question.textChanged.connect(self.edited)
        area.addWidget(self.question)
        self.note = label("", "soft", "small", True)
        self.question.located.connect(self.note.setText)
        self.question.paste_failed.connect(self.alert)
        area.addWidget(self.note)
        self.fixes = QWidget()
        actions = row(self.fixes, gap=4)
        self.locate = button("Localizar", self.question.locate, role="ghost")
        self.correct = button("Revisar corrección", lambda: self.question.correct(self))
        actions.addWidget(self.locate)
        actions.addWidget(self.correct)
        self.fixes.hide()
        area.addWidget(self.fixes)
        self.prepare_btn = button("Preparar vista", self.prepare, "eye", "primary", "Preparar vista (Ctrl+Intro)")
        self.save_btn = button("Guardar vista privada", self.save, "save", "normal", "Guardar vista privada (Ctrl+S)")
        self.folder_btn = button("Abrir carpeta", self.folder, "folder")
        self.review_btn = button("Revisar con IA", self.confirm, "right", "primary")
        self.show_btn = button("Ver informe de ejemplo", self.open_report, "file")
        for control in (self.prepare_btn, self.save_btn, self.folder_btn, self.show_btn, self.review_btn):
            area.addWidget(control)
        layout.addWidget(lower)
        return side

    def alert(self, message, *, recover=False):
        self.retry_btn.setVisible(recover)
        self.dismiss.setText("Volver a la revisión" if recover else "")
        self.dismiss.setAccessibleName(self.dismiss.text() or "Cerrar aviso")
        self.message.setToolTip("")
        self.message.setAccessibleName(message)
        self.message.setText(message)
        self.notice.show()

    def info(self, badge, title, detail, choose=False):
        self.stack.setCurrentIndex(0)
        self.badge.setText(badge)
        self.title.setText(title)
        self.description.setText(detail)
        self.rechoose.setVisible(choose)
        self.rechoose.setText("Reintentar con otra carpeta" if self.retry_json and not self.source else "Elegir otro repositorio")

    def details(self):
        if not self.source or self.replacement or not self.pair.isEnabled():
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Referencias Git")
        box = column(dialog, (24, 20, 24, 20), 12)
        box.addWidget(label(self.source.provenance, kind="strong"))
        refs = [("Base efectiva", self.source.base), ("Candidato", self.source.candidate)]
        if self.git and self.git.head:
            refs.append(("HEAD en la última consulta", self.git.head))
        for key, oid in refs:
            box.addWidget(label(key, "soft"))
            value = label(oid, kind="code")
            value.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
            box.addWidget(value)
        box.addWidget(button("Cerrar", dialog.accept))
        dialog.exec()

    def event(self, event):
        if event.type() == QEvent.WindowActivate and hasattr(self, "focus_timer"):
            self.focus_timer.start()
        return super().event(event)

    def poll_git(self):
        if self.isActiveWindow() or (self.consent and self.consent.isActiveWindow()):
            self.refresh_git()

    def refresh_git(self):
        if not self.source or self.source.origin != "local" or not self.isVisible():
            return
        self.focus_timer.stop()
        if self.checking:
            self.recheck = True
            return
        self.checking = True
        self.check_btn.setEnabled(False)
        self.check_btn.setText("Comprobando…")
        self.check_source = self.source
        self.check_attempt = self.consent.attempt.id if self.consent else None
        job = Job(0, partial(git_state.check, self.source))
        job.signal.done.connect(self.git_finished, Qt.QueuedConnection)
        self.pool.start(job)

    @Slot(int, object, str)
    def git_finished(self, _, state, error):
        self.checking = False
        self.check_btn.setText("Comprobar Git")
        self.check_btn.setEnabled(True)
        source, self.check_source = self.check_source, None
        state = state if not error else git_state.State()
        current = source is self.source and self.isVisible()
        dialog = self.consent
        if self.recheck:
            self.recheck = False
            if current and dialog and self.check_attempt == dialog.attempt.id:
                dialog.observed(state, superseded=True)
            self.refresh_git()
            return
        if not current:
            return
        self.git = state
        message, tone = self.git.describe(source.candidate, source.branch)
        self.git_note.setText(message)
        style.set_tone(self.git_note, tone)
        if dialog and self.check_attempt == dialog.attempt.id:
            dialog.observed(self.git)

    def update_comparison(self):
        if self.source and self.source.origin == "local" and not self.busy and not self.consent:
            self.start("latest", partial(session.latest, self.source))

    def begin_navigation(self):
        # El selector y exec() procesan señales en un bucle anidado. La nueva
        # intención retira la apertura anterior antes de entrar en ese bucle.
        if self.replacement or self.consent or self.busy in ("save", "review"):
            return False
        if self.busy in ("inspect", "reopen", "demo", "latest"):
            if self.source:
                self.serial += 1
                self.busy = ""
                self.retry_json = None
                self.set_transition(False)
                self.phase.setText(self.current_phase())
            else:
                self.home()
        return True

    def choose(self):
        if not self.begin_navigation():
            return
        path = QFileDialog.getExistingDirectory(self, "Elige la raíz del repositorio Git", str(Path.home()))
        if path and self.isVisible():
            self.start("inspect", partial(session.inspect, Path(path)))

    def reopen(self):
        if not self.begin_navigation():
            return
        path, _ = QFileDialog.getOpenFileName(self, "1 de 2 · Abre la vista guardada", str(Path.home()),
                                              "Vista privada (*.json);;Todos los archivos (*)")
        if path and self.isVisible():
            self.retry_folder(Path(path))

    def choose_or_retry(self):
        if self.source:
            self.choose()
        else:
            self.recover()

    def recover(self):
        if self.retry_json:
            self.retry_folder()
        else:
            self.choose()

    def retry_folder(self, path=None):
        if not self.begin_navigation():
            return
        repo = QFileDialog.getExistingDirectory(self, "2 de 2 · Carpeta del repositorio original", str(Path.home()))
        if repo and self.isVisible():
            path = path or self.retry_json
            self.start("reopen", partial(session.reopen, Path(repo), path), retry_json=path)

    def prepare(self):
        if self.source and not self.busy and not self.consent and self.prepare_btn.isVisible() and self.prepare_btn.isEnabled():
            self.refresh_git()
            self.start("prepare", partial(session.prepare, self.source, self.files.chosen.copy(),
                                          self.question.document().toRawText()))

    def save(self):
        if self.consent or self.busy or self.saved or not self.validated or not self.validated.data:
            return
        self.start("save", partial(session.save, self.validated))

    def folder(self):
        if self.saved and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.saved.parent))):
            self.alert("Abre la ubicación indicada desde el explorador de archivos.")

    def confirm(self):
        view = self.validated
        if self.busy or self.consent or self.replacement or not view or view.origin != "local":
            return
        try:
            dialog = Consent(self, review.freeze(view))
        except ValueError as exc:
            self.alert(session.error_message(exc))
            return
        self.consent = dialog
        self.phase.setText("Pendiente de autorización")
        dialog.finished.connect(partial(self.decide, dialog, self.serial))
        dialog.open()
        self.poll.setInterval(5000)
        self.refresh_git()

    def decide(self, dialog, serial, response):
        if self.consent is not dialog:
            return
        self.consent = None
        self.poll.setInterval(30000)
        self.phase.setText("Resultado" if self.report.outcome else "Inspección local")
        attempt = dialog.attempt
        if (response == QDialog.Accepted and dialog.approved and not dialog.expired and not self.busy
                and dialog.executable == dialog.authorized_executable
                and self.serial == serial and attempt.session is self.validated
                and attempt.paths == tuple(self.files.chosen)
                and attempt.criterion == self.question.document().toRawText().strip(" ")):
            self.start("review", partial(review.execute, attempt, dialog.authorized_executable))

    def update_result_button(self):
        if self.validated:
            self.show_btn.setVisible(bool(self.report.outcome or self.validated.origin == "demo")
                                     and self.stack.currentWidget() is not self.report)

    def open_report(self):
        if self.busy or not self.validated:
            return
        if self.validated.origin == "demo":
            try:
                self.present_report(review.example(self.validated))
            except ValueError:
                self.alert("No se pudo verificar la cita de este ejemplo.")
        elif self.report.outcome:
            self.stack.setCurrentWidget(self.report)
            self.report.back_btn.setFocus()

    def present_report(self, outcome):
        demo = self.validated.origin == "demo"
        self.phase.setText("Ejemplo simulado · sin IA · sin envío" if demo else "Resultado")
        self.stack.setCurrentWidget(self.report)
        self.report.show_result(outcome, demo, self.dark)
        self.status.setText("Demo · Sin envío" if demo else
                            "Informe · Sin pruebas" if outcome.status == "available" else "Sin informe válido")
        if not demo:
            self.review_btn.setText("Nueva revisión con IA")
            self.show_btn.setText("Ver resultado")
            self.update_result_button()

    def back(self):
        if self.validated:
            self.focus_file(self.files.chosen[0])
            self.reader.editor.setFocus()

    def focus_file(self, path):
        for i in range(self.files.count()):
            item = self.files.item(i)
            if item.data(Qt.UserRole + 2) == path:
                if item is self.files.currentItem():
                    self.navigate(item)
                else:
                    self.files.setCurrentItem(item)
                self.files.scrollToItem(item)
                return

    def jump(self, finding):
        if self.validated and self.stack.currentWidget() is self.report:
            self.focus_file(finding["archivo"])
            if not self.reader.reveal(finding["lado"], finding["linea"], finding["evidencia"]):
                self.alert("No se pudo localizar la cita en la versión seleccionada.")

    def invalidate(self):
        self.serial += 1
        self.busy = ""
        self.validated = self.saved = None
        if self.consent:
            self.consent.reject()
        self.phase.setText("Inspección local")
        self.report.clear()
        self.reader.clear()
        self.review_btn.hide()
        self.show_btn.hide()
        self.foot.hide()
        self.save_btn.hide()
        self.folder_btn.hide()
        self.notice.hide()

    def replace_allowed(self, target):
        if self.replacement:
            return False
        if not self.source or self.source.origin != "local":
            return True
        if not self.report.outcome and (self.saved or not (
                self.files.chosen or self.question.document().toRawText())):
            return True
        dialog = QDialog(self)
        dialog.setWindowTitle("Cambiar de revisión")
        box = column(dialog, (22, 18, 22, 18), 14)
        box.addWidget(label("¿Dejar la revisión actual?", kind="title"))
        detail = ("Se conservarán la pregunta y los archivos que sigan siendo elegibles. "
                  "Tendrás que preparar otra vista y volver a comprobarla."
                  if target == "Actualizar comparación" else
                  "Se cerrarán la selección, la pregunta y cualquier resultado abierto. "
                  "Las vistas guardadas seguirán en disco.")
        box.addWidget(label(detail, wrap=True))
        actions = row()
        keep = button("Conservar esta revisión", dialog.reject)
        actions.addWidget(keep)
        proceed = button(target, dialog.accept, role="primary")
        proceed.setAutoDefault(False)
        actions.addWidget(proceed)
        box.addLayout(actions)
        style.theme(dialog, self.dark)
        keep.setFocus()
        self.replacement = dialog
        try:
            return dialog.exec() == QDialog.Accepted
        finally:
            self.replacement = None
            dialog.deleteLater()

    def return_home(self):
        if not self.begin_navigation():
            return
        serial = self.serial
        if self.replace_allowed("Volver al inicio") and serial == self.serial:
            self.home()

    def home(self):
        if self.busy in ("save", "review"):
            return
        self.invalidate()
        self.poll.stop()
        self.git_bar.hide()
        self.git = None
        self.source = self.retry_json = None
        self.set_transition(False)
        self.files.clear()
        self.files.chosen.clear()
        self.name.clear()
        self.name.setAccessibleName("")
        self.name.setToolTip("")
        self.pair.setText("")
        self.message.clear()
        self.question.clear()
        self.welcome.demo.setEnabled(True)
        self.origin.clear()
        self.pages.setCurrentIndex(0)
        self.note.clear()
        self.choose_btn.hide()
        self.open_btn.hide()
        self.brand.setFocusPolicy(Qt.NoFocus)
        self.brand.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.welcome.choose.setFocus()

    def set_transition(self, pending):
        # Keep the existing widgets, selections and undo history in place.
        self.split.setEnabled(not pending)
        self.pair.setEnabled(not pending)
        self.latest_btn.setEnabled(not pending)

    def start(self, action, operation, *, retry_json=None):
        if self.replacement or self.busy in ("save", "review"):
            return
        if action in ("inspect", "reopen", "demo", "latest"):
            if self.consent:
                self.consent.reject()
            if self.busy == "prepare":
                self.edited()
            self.retry_json = retry_json
            self.notice.hide()
            if self.source:
                self.set_transition(True)
                self.phase.setText("Comprobando apertura…" if self.source.origin != "demo" else self.current_phase())
            else:
                self.welcome.demo.setEnabled(False)
                self.pages.setCurrentIndex(1)
                self.choose_btn.show()
                self.open_btn.show()
                self.brand.setFocusPolicy(Qt.StrongFocus)
                self.brand.setAttribute(Qt.WA_TransparentForMouseEvents, False)
                self.name.setText("Preparando inspección…")
                self.origin.clear()
                self.pair.hide()
                self.split.widget(0).hide()
                self.info("Git local", "Comprobando los materiales…",
                          "Puedes elegir otro repositorio en cualquier momento.")
        elif action == "prepare":
            self.prepare_btn.setEnabled(False)
            self.info("Git local", "Validando el contenido…", "Se están comprobando las versiones elegidas.")
        elif action == "review":
            self.set_inputs(False)
            self.notice.hide()
            self.report.clear()
            self.back()
            self.phase.setText("Revisión en curso")
            self.status.setText("Envío autorizado · Esperando el resultado…")
            self.review_btn.setText("Revisando…")
            self.show_btn.hide()
        elif action == "save":
            self.save_btn.setText("Guardando…")
            self.set_inputs(False)
        self.serial += 1
        self.busy = action
        job = Job(self.serial, operation)
        job.signal.done.connect(self.finish, Qt.QueuedConnection)
        self.pool.start(job)

    def set_inputs(self, enabled):
        for widget in (self.choose_btn, self.open_btn, self.brand, self.files, self.question, self.save_btn,
                       self.review_btn, self.show_btn, self.latest_btn):
            widget.setEnabled(enabled)

    @Slot(int, object, str)
    def finish(self, serial, result, error):
        if serial != self.serial:
            return
        action, self.busy = self.busy, ""
        if action == "review":
            self.set_inputs(True)
            self.notice.hide()
            self.present_report(result if not error else review.Outcome(
                "technical", "No se pudo comprobar el resultado. El envío puede haber comenzado."))
            return
        if action == "save":
            self.set_inputs(True)
            self.save_btn.setText("Guardar vista privada")
            if error:
                self.alert(error)
            else:
                self.notice.hide()
                self.saved = result
                self.save_btn.hide()
                self.folder_btn.show()
                self.note.setText("Vista privada en ~/" + session.display(result.parent.name)
                                  + "/" + result.name + "\nConserva el JSON y ambos commits.")
            return
        if action != "prepare" and self.source:
            self.phase.setText(self.current_phase())
            if action == "latest" and not error and (result.base, result.candidate) == (
                    self.source.base, self.source.candidate):
                self.set_transition(False)
                self.refresh_git()
                self.alert("La comparación ya corresponde a HEAD. Las ediciones sin commit quedan fuera.")
                return
            if not error:
                self.busy = action
                accepted = self.replace_allowed("Actualizar comparación" if action == "latest"
                                                else "Abrir nueva revisión")
                if self.serial != serial:
                    return
                self.busy = ""
                if not accepted:
                    self.set_transition(False)
                    return
            self.set_transition(False)
            if error:
                self.alert(error + " Tu revisión anterior se conserva.", recover=True)
                return
        if error:
            if action == "prepare":
                self.refresh_git()
                self.edited()
                self.alert(error)
            else:
                self.info("Sin validar", "No se pudo abrir la vista" if action == "reopen" else
                          "No se pudo inspeccionar el cambio", error, True)
                self.name.setText("Inspección detenida")
            return
        if action != "prepare":
            self.invalidate()
            self.source = None
            selected = self.files.chosen.copy() if action == "latest" else []
            if action != "latest":
                self.question.clear()
            self.prepare_btn.hide()
            self.present(result, selected)
            removed = [path for path in selected if path not in self.files.chosen]
            if removed:
                names = [session.display(path) for path in removed]
                short = [self.message.fontMetrics().elidedText(name, Qt.ElideMiddle, 182) for name in names]
                prefix = "Ya no se pueden marcar en este cambio: "
                self.alert(prefix + ", ".join(short))
                self.message.setAccessibleName(prefix + ", ".join(names))
                self.message.setToolTip("\n".join(names).replace("<", r"\u003c"))
        else:
            self.refresh_git()
        if result.materials:
            self.show_valid(result)

    def current_phase(self):
        if self.source and self.source.origin == "demo":
            return "Ejemplo simulado · sin IA · sin envío"
        return "Resultado" if self.report.outcome else "Inspección local"

    def present(self, source, selected=()):
        self.source = source
        self.phase.setText(self.current_phase())
        self.name.setText(session.display(source.repo.name) if source.repo else source.demo_title)
        self.name.setAccessibleName(self.name.text())
        self.name.setToolTip(self.name.text().replace("<", r"\u003c"))
        self.origin.setText(source.provenance)
        self.poll.stop()
        self.git = None
        self.git_bar.setVisible(source.origin == "local")
        if source.origin == "local":
            self.git_note.setText("Comprobando el estado de Git…")
            style.set_tone(self.git_note, "soft")
            self.poll.start()
            self.refresh_git()
        self.pair.setText(f"{source.base[:10]} → {source.candidate[:10]}")
        self.pair.show()
        self.split.widget(0).show()
        self.retry_json = None
        self.files.populate(source, selected)
        editable = source.origin == "local"
        self.question.setReadOnly(not editable)
        self.question.setEnabled(not editable or bool(source.scope["total_elegibles_por_metadatos"]))
        self.counter.setVisible(editable)
        self.fixes.hide()
        style.set_tone(self.note, "soft")
        self.prompt.setText({"local": "¿Qué quieres comprobar?", "history": "Criterios guardados",
                             "demo": "Pregunta del ejemplo"}[source.origin])
        if source.scope:
            self.total.setText(f"Cambios   {source.scope['total_cambiadas']}")
        else:
            self.total.setText("Selección guardada")
        if editable:
            self.edited()
        else:
            criteria = source.materials["criterios"]
            self.question.setPlainText("\n\n".join(session.display(c) for c in criteria))
            self.count.setText(f"{len(criteria)} criterio" + ("s" if len(criteria) > 1 else ""))
        if self.files.count():
            self.files.setCurrentRow(1)
            self.files.setFocus()

    def edited(self):
        if not self.source or self.source.origin != "local":
            return
        self.set_transition(False)
        self.invalidate()
        question = self.question.document().toRawText()
        self.question.reset_location()
        diagnosis = diagnose(question)
        valid = diagnosis.valid
        count = len(self.files.chosen)
        marked = "1 marcado" if count == 1 else f"{count} marcados"
        self.count.setText(marked + " · máx. 3")
        self.counter.setText(f"{diagnosis.length} / 500")
        self.fixes.setVisible(bool(diagnosis.count))
        self.correct.setVisible(diagnosis.proposal is not None)
        style.set_tone(self.note, "warn" if question and not valid else "soft")
        self.prepare_btn.show()
        self.prepare_btn.setEnabled(bool(count and valid))
        self.note.setText(diagnosis.explanation(question) if not valid else
                          "Tu pregunta será el criterio. Se valida en local, sin enviar código ni incluir ediciones sin commit.")
        if not self.source.scope["total_elegibles_por_metadatos"]:
            self.info("Sin selección", "Ningún archivo elegible" if self.files.count() else "Sin diferencias",
                      "Consulta los motivos de exclusión antes de cambiar de proyecto." if self.files.count()
                      else "Los dos commits tienen el mismo contenido.", True)
        elif not count:
            self.info("Selección de archivos", "Marca de uno a tres archivos",
                      "Las casillas indican el orden de selección. Puedes explorar la lista sin incluir archivos.")
        elif not valid:
            self.info("Pregunta de revisión", "Revisa la pregunta" if question else "Escribe qué quieres comprobar",
                      "Usa una sola línea de hasta 500 caracteres imprimibles." if question else
                      "Una pregunta concreta te ayudará a decidir si falta algún archivo.")
        else:
            self.info("Selección preparada", "Comprueba el alcance",
                      "Pulsa Preparar vista para leer el parche y las versiones completas. ¿Falta algún archivo?")

    def show_valid(self, result):
        self.validated = result
        self.prepare_btn.hide()
        self.foot.show()
        self.status.setText("Demo · Sin envío" if result.origin == "demo" else "Vista local · Sin envío")
        self.save_btn.setVisible(result.data is not None)
        self.review_btn.setText("Revisar con IA")
        self.review_btn.setVisible(result.origin == "local")
        self.show_btn.setText("Ver informe de ejemplo")
        self.show_btn.setVisible(result.origin == "demo")
        outside = []
        if result.origin == "history":
            note = "Solo lectura. Para revisar con IA, abre el proyecto, compara los SHA y prepara una vista nueva."
            context = "Sin inventario histórico. Comprueba si la selección basta."
        else:
            missing = result.scope["total_elegibles_por_metadatos"] - len(self.files.chosen)
            excluded = result.scope["total_excluidas"]
            if excluded:
                outside.append(f"{excluded} fuera del filtro")
            if missing:
                outside.append(f"{missing} sin marcar")
            context = ("Contexto parcial · " + " y ".join(outside) + ". ¿Basta la selección?"
                       if outside else "Comprueba si estos archivos bastan para responder.")
            note = ("El JSON incluye los archivos completos. Revisar requiere autorización."
                    if result.data else "Ejemplo sintético. El repositorio es temporal y la vista no se guarda.")
        style.set_tone(self.context, "warn" if result.origin == "history" or outside else "soft")
        self.context.setText(context)
        self.note.setText(note)
        current = self.files.currentItem()
        if not current or current.data(Qt.UserRole + 2) not in self.files.chosen:
            self.focus_file(self.files.chosen[0])
        else:
            self.navigate(current)
        self.reader.editor.setFocus()

    def navigate(self, item):
        if not item or not item.data(Qt.UserRole):
            return
        if self.validated:
            for file in self.validated.materials["archivos"]:
                if file["archivo"] == item.data(Qt.UserRole + 2):
                    self.reader.show_file(file, self.validated.text)
                    self.stack.setCurrentWidget(self.reader)
                    self.files.scrollToItem(item)
                    return
            self.reader.clear()
            reason = item.data(Qt.UserRole)[3]
            self.info("Fuera de la vista", reason or "Archivo sin marcar",
                      "Elige un archivo numerado para volver al parche.")

    def closeEvent(self, event):
        if self.busy in ("save", "review"):
            event.ignore()
            self.alert("Guardando la vista privada. Espera para comprobar su ubicación."
                       if self.busy == "save" else
                       "Espera a que termine la revisión. El envío puede haber comenzado.")
            return
        if self.consent:
            self.consent.reject()
        self.serial += 1
        if self.replacement:
            self.replacement.reject()
        self.busy = ""
        self.set_transition(False)
        self.poll.stop()
        self.focus_timer.stop()
        self.pool.clear()
        super().closeEvent(event)
