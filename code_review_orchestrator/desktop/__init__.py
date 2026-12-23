"""Entrada opcional al escritorio. El resto de CRO no necesita Qt."""

import ctypes
import os
import sys
import tempfile

VERSION = "2.3.0"


def _check_x11():
    # Comprobar la conexión antes de que Qt aborte por falta de pantalla.
    try:
        x11 = ctypes.CDLL("libX11.so.6")
        x11.XOpenDisplay.restype = ctypes.c_void_p
        connection = x11.XOpenDisplay(None)
        if not connection:
            raise OSError
        x11.XCloseDisplay(ctypes.c_void_p(connection))
    except OSError:
        raise RuntimeError("No se pudo abrir la pantalla. Inicia CRO en la sesión gráfica local.") from None


def _run(private):
    from PySide6.QtCore import QLibraryInfo, QSettings
    from PySide6.QtWidgets import QApplication
    from .window import MainWindow

    if sys.platform == "linux" and os.environ.get("QT_QPA_PLATFORM", "xcb") == "xcb":
        if not os.environ.get("WAYLAND_DISPLAY"):
            _check_x11()
            try:
                plugins = QLibraryInfo.path(QLibraryInfo.PluginsPath)
                ctypes.CDLL(os.path.join(plugins, "platforms/libqxcb.so"))
            except OSError:
                raise RuntimeError("Falta una biblioteca X11 de Qt. Comprueba libxcb-cursor0 y las "
                                   "dependencias de libqxcb.so.") from None

    for fmt in (QSettings.NativeFormat, QSettings.IniFormat):
        QSettings.setPath(fmt, QSettings.UserScope, private)
    app = QApplication(["cro-gui"])
    app.setDesktopFileName("org.cro.ReviewDesktop")
    app.setApplicationDisplayName("Code Review Orchestrator")
    app.setApplicationVersion(VERSION)
    app.setStyle("Fusion")
    font = app.font()
    font.setFamilies(["Ubuntu Sans", "Noto Sans", "DejaVu Sans"])
    font.setPixelSize(14)
    app.setFont(font)
    window = MainWindow()
    window.show()
    status = app.exec()
    # Terminar las tareas ya iniciadas antes de destruir Qt y sus señales.
    window.pool.waitForDone()
    return status


def main():
    # El selector nativo GTK guarda los recientes en XDG_DATA_HOME. Aislar
    # antes de cargar Qt, sin alterar los ajustes de la sesión de escritorio.
    previous = os.environ.get("XDG_DATA_HOME")
    try:
        with tempfile.TemporaryDirectory(prefix="cro-qt-") as private:
            os.environ["XDG_DATA_HOME"] = private
            return _run(private)
    except RuntimeError as exc:
        print(f"cro gui: {exc}", file=sys.stderr)
        return 2
    except ImportError:
        print("cro gui: falta PySide6 o una biblioteca de Qt. Usa el Python del entorno "
              "gráfico con PySide6-Essentials. Consulta el README.", file=sys.stderr)
        return 2
    finally:
        if previous is None:
            os.environ.pop("XDG_DATA_HOME", None)
        else:
            os.environ["XDG_DATA_HOME"] = previous
