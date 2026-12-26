"""
Linter asíncrono basado en pyflakes, corrido en un QThread para no congelar
la interfaz mientras se escribe. El editor lo dispara con "debounce" (espera
a que el usuario deje de escribir un momento) desde editor_widget.py.
"""
import ast

from PyQt5.QtCore import QThread, pyqtSignal

try:
    from pyflakes.checker import Checker
    HAS_PYFLAKES = True
except Exception:
    HAS_PYFLAKES = False

_LINTABLE_EXTENSIONS = (".py", ".pyw")


class LintWorker(QThread):
    """Analiza `code` en un hilo aparte y emite la lista de problemas
    encontrados: [{"line": int, "col": int, "message": str}, ...]."""

    resultsReady = pyqtSignal(list, str)  # problemas, snapshot del código analizado

    def __init__(self, code, filename, parent=None):
        super().__init__(parent)
        self.code = code
        self.filename = filename

    def run(self):
        problems = []
        ext = _ext(self.filename)
        if HAS_PYFLAKES and ext in _LINTABLE_EXTENSIONS:
            try:
                tree = ast.parse(self.code, filename=self.filename or "untitled.py")
                checker = Checker(tree, filename=self.filename or "untitled.py")
                for msg in checker.messages:
                    try:
                        text = msg.message % msg.message_args
                    except Exception:
                        text = str(msg.message)
                    problems.append({
                        "line": msg.lineno,
                        "col": getattr(msg, "col", 0),
                        "message": text,
                    })
            except SyntaxError as exc:
                problems.append({
                    "line": exc.lineno or 1,
                    "col": max((exc.offset or 1) - 1, 0),
                    "message": f"SyntaxError: {exc.msg}",
                })
            except Exception as exc:
                problems.append({"line": 1, "col": 0, "message": f"Error del linter: {exc}"})
        self.resultsReady.emit(problems, self.code)


def _ext(filename):
    import os
    return os.path.splitext(filename or "")[1].lower()


def is_lintable(filename):
    return HAS_PYFLAKES and _ext(filename) in _LINTABLE_EXTENSIONS
