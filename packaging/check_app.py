"""Installed-app smoke test. Run only in a disposable HOME with a generated reviewer."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch


QUESTION = ("¿Las nuevas pruebas cubren correctamente los cambios introducidos en abstention.py? "
            "Identifica posibles regresiones, casos límite sin comprobar e inconsistencias "
            "entre la implementación y las pruebas.")


def fixture(home):
    # This is the only stage that imports the test infrastructure from the source tree.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from evals.compare_review_runs.fixtures import git_fixture
    from tests.test_reviewer_configuration import ReviewerConfigurationTests

    repo = home / "proyecto"
    storage = home / "base.git"
    source = "def abstain(score, threshold):\n    return score < threshold\n"
    tests = "from abstention import abstain\n\n\ndef test_low():\n    assert abstain(0.1, 0.5)\n"
    ids = git_fixture(storage, [({"abstention.py": source}, None), ({
        "abstention.py": source.replace("<", "<="), "test_abstention.py": tests,
        "README.md": "Política de umbral\n"}, 1)])
    subprocess.run(["git", "-C", storage, "worktree", "add", "-q", "--detach",
                    repo, ids[2]], check=True, timeout=15)
    (repo / "abstention.py").write_text("UNCOMMITTED\n")
    (home / "bin").mkdir(mode=0o700)
    stub = SimpleNamespace(root=home, fake=home / "bin/codex", events=home / "events.json",
                           calls=home / "calls.jsonl")
    stub.events.write_text("[]")
    ReviewerConfigurationTests.configure_fake(stub, capture_inputs=True, findings=[{
        "archivo": "test_abstention.py", "lado": "candidato", "linea": 5,
        "evidencia": "assert abstain(0.1, 0.5)",
        "impacto": "La prueba seguiría pasando si se deshiciera el cambio de operador.",
        "comprobacion": "Añade un caso que compare una puntuación igual al umbral.",
    }])


def save_previous(app_root):
    """Create the private preview with the installed v2.3.0 code."""
    sys.path.insert(0, str(app_root))
    from code_review_orchestrator.desktop import VERSION, session

    assert VERSION == "2.3.0" and Path(session.__file__).resolve().is_relative_to(app_root)
    view = session.prepare(session.inspect(Path.home() / "proyecto"), ["abstention.py"], QUESTION)
    path = session.save(view)
    assert path.read_bytes() == view.data and path.stat().st_mode & 0o077 == 0
    print(path)


def check(app_root, previous=None):
    sys.path.insert(0, str(app_root))
    from PySide6 import QtCore
    from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QPushButton
    from code_review_orchestrator.desktop import window, review, VERSION

    assert Path(window.__file__).resolve().is_relative_to(app_root)
    assert Path(QtCore.__file__).resolve().is_relative_to(app_root)
    assert VERSION == "2.4.0"
    home = Path.home()
    repo = home / "proyecto"
    stub = home / "bin/codex"
    calls = home / "calls.jsonl"
    assert stub.is_file() and not stub.is_symlink() and review.locate(repo) == stub
    assert b"fixture-codex 1.0" in stub.read_bytes()
    app = QApplication(["cro-gui"])
    app.setStyle("Fusion")
    w = window.MainWindow()
    w.show()
    assert any(label.isVisible() and label.text() == VERSION for label in w.findChildren(QLabel))

    def idle():
        deadline = time.monotonic() + 30
        while (w.busy or w.checking) and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.005)
        app.processEvents()
        assert not w.busy and not w.checking

    w.welcome.demo.click()
    idle()
    assert w.validated.origin == "demo" and not w.review_btn.isVisible()
    w.show_btn.click()
    assert "Ejemplo simulado" in w.report.heading.text()
    w.report.back_btn.click()
    assert "+subtotal = 0" in w.reader.editor.toPlainText()
    w.home()
    w.welcome.advanced.click()
    idle()
    assert len(w.files.chosen) == 3 and not w.git_bar.isVisible()
    w.show_btn.click()
    jump, = [b for b in w.report.findChildren(QPushButton) if "Línea 6" in b.text()]
    jump.click()
    assert w.reader.editor.textCursor().selectedText() == "shipping = shipping_fee(subtotal)"
    w.confirm()
    w.save()
    assert not w.consent and not w.saved
    w.home()

    if previous:
        with (patch.object(QFileDialog, "getOpenFileName", return_value=(str(previous), "")),
              patch.object(QFileDialog, "getExistingDirectory", return_value=str(repo))):
            w.welcome.open.click()
        idle()
        assert w.validated.origin == "history" and not w.review_btn.isVisible()
        assert w.validated.materials == json.loads(previous.read_bytes())["materiales"]
        assert w.files.chosen == ["abstention.py"] and w.question.isReadOnly()
        w.close()
        print("CRO_UPGRADE 2.3.0 -> 2.4.0: both demos and read-only preview with original materials OK")
        return

    assert not calls.exists()

    def prepare():
        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(repo)):
            w.welcome.choose.click()
        idle()
        assert w.source.scope["total_excluidas"] == 1
        for index in (2, 1):
            w.files.toggle(w.files.item(index))
        assert w.git.modified and "sin commit" in w.git_note.text()
        mime = QtCore.QMimeData()
        mime.setData("text/plain;charset=UTF-8", "\ufeffA\u202eB".encode())
        w.question.insertFromMimeData(mime)
        assert not w.prepare_btn.isEnabled() and "U+FEFF" in w.note.text()
        w.locate.click()
        w.locate.click()
        assert "U+202E" in w.note.text() and w.question.textCursor().selectedText() == "\u202e"
        w.question.setPlainText(QUESTION.replace(" ", "\u00a0", 1))
        assert not w.prepare_btn.isEnabled() and "U+00A0" in w.note.text()
        QtCore.QTimer.singleShot(0, lambda: app.activeModalWidget().accept())
        w.correct.click()
        assert w.question.document().toRawText() == QUESTION
        w.prepare_btn.click()
        idle()
        assert w.files.chosen == ["test_abstention.py", "abstention.py"]
        assert "UNCOMMITTED" not in w.validated.text and w.validated.materials["criterios"] == [QUESTION]

    prepare()
    original = w.validated.data
    with patch.object(QFileDialog, "getExistingDirectory", return_value=str(home)):
        w.choose_btn.click()
    idle()
    assert w.validated.data == original and w.notice.isVisible()
    w.dismiss.click()
    w.save_btn.click()
    idle()
    saved = w.saved
    assert saved.read_bytes() == original and saved.stat().st_mode & 0o077 == 0
    with (patch.object(QFileDialog, "getOpenFileName", return_value=(str(saved), "")),
          patch.object(QFileDialog, "getExistingDirectory", return_value=str(repo))):
        w.open_btn.click()
    idle()
    assert w.validated.origin == "history" and not w.review_btn.isVisible()
    assert w.validated.materials == json.loads(original)["materiales"]
    w.home()
    prepare()
    assert w.validated.data == original
    w.review_btn.click()
    idle()
    w.consent.cancel.click()
    assert not calls.exists() and not list(home.glob("cro-revision-*"))
    w.review_btn.click()
    idle()
    assert w.consent.executable == stub and w.consent.send.isEnabled()
    (repo / "nuevo.py").touch()
    w.consent.send.click()
    idle()
    assert w.consent and "archivos nuevos" in w.consent.git.text() and not calls.exists()
    expired = w.consent.attempt.id
    assert w.consent.expired and not w.consent.send.isEnabled()
    w.consent.send.click()
    idle()
    assert not calls.exists() and w.validated.data == original
    w.consent.cancel.click()
    w.review_btn.click()
    idle()
    assert w.consent.attempt.id != expired and w.consent.executable == stub
    assert "archivos nuevos" in w.consent.git.text() and w.consent.send.isEnabled()
    w.consent.send.click()
    idle()
    result = w.report.outcome
    assert result.status == "available", result.message
    received = json.loads((home / "recibido.json").read_bytes())
    for key in ("esquema", "materiales", "instrucciones"):
        assert received[key] == json.loads(original)[key]
    assert len(list(home.glob("cro-revision-*"))) == 1
    assert sum("--sandbox" in json.loads(line) for line in calls.read_text().splitlines()) == 1
    link, = [b for b in w.report.findChildren(QPushButton) if "Línea 5" in b.text()]
    link.click()
    assert w.reader.tabs.currentIndex() == 2 and w.reader.editor.textCursor().blockNumber() == 4
    assert w.reader.editor.textCursor().selectedText() == result.findings[0]["evidencia"]
    assert (repo / "abstention.py").read_text() == "UNCOMMITTED\n"
    w.close()
    print("CRO", VERSION, "from", app_root, "Qt", QtCore.qVersion(),
          "both demos, correction, Git status, failed open, save, reopen, consent, fake review and jumps OK")


if __name__ == "__main__":
    if sys.argv[1] == "--fixture":
        fixture(Path(sys.argv[2]).resolve(strict=True))
    elif sys.argv[1] == "--save-previous":
        save_previous(Path(sys.argv[2]).resolve(strict=True))
    else:
        check(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]) if len(sys.argv) == 3 else None)
