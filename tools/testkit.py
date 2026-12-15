"""Ayudas para las pruebas de interfaz: que ningún cartel o diálogo modal deje una prueba esperando un clic
(por ejemplo en GitHub Actions, sin pantalla). Los carteles se imprimen en la salida en vez de mostrarse."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox


def _report(kind):
    def f(parent, title, text, *a, **k):
        print(f"[{kind}] {title}: {text}")
        return QMessageBox.Yes if kind == "pregunta" else QMessageBox.Ok
    return staticmethod(f)


def guard(app):
    QMessageBox.critical = _report("ERROR")
    QMessageBox.warning = _report("aviso")
    QMessageBox.information = _report("info")
    QMessageBox.question = _report("pregunta")

    def close_modal():
        w = QApplication.activeModalWidget()
        if w is not None:
            print(f"[diálogo cerrado por la prueba] {w.windowTitle()}")
            w.reject() if hasattr(w, "reject") else w.close()

    t = QTimer(app)
    t.setInterval(3000)
    t.timeout.connect(close_modal)
    t.start()
    app._revpcb_guard = t
