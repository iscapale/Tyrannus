"""Corre la suite de tests del proyecto (pytest, que también sabe correr
tests escritos con unittest) en segundo plano (QProcess, sin congelar la
UI) y devuelve resultados estructurados con archivo+línea de cada test,
para marcarlos ✓/✗ en un panel y poder saltar directo a cada uno."""
import os
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET

from PyQt5.QtCore import QObject, QProcess, pyqtSignal

_TRACEBACK_LINE_RE = re.compile(r"([^\s:]+\.py):(\d+):")


class TestResult:
    """Un test individual, ya corrido."""

    def __init__(self, classname, name, file, line, status, message=""):
        self.classname = classname
        self.name = name
        self.file = file          # ruta relativa al projecto, o None
        self.line = line          # 1-indexada, o None
        self.status = status      # "passed" | "failed" | "error" | "skipped"
        self.message = message    # traceback/mensaje de falla, si aplica

    @property
    def full_name(self):
        return f"{self.classname}::{self.name}" if self.classname else self.name


class TestRunner(QObject):
    """Corre pytest sobre `project_root` (o solo sobre `target_path`, un
    archivo o carpeta puntual dentro del proyecto) de forma asíncrona.

    Señales:
    - started()
    - finished(list_de_TestResult, resumen_str)
    - failedToRun(mensaje_str) — pytest no está disponible, o no se
      encontraron tests, o el proceso no se pudo lanzar."""

    started = pyqtSignal()
    finished = pyqtSignal(list, str)
    failedToRun = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process = None
        self._xml_path = None
        self._project_root = None

    def is_running(self):
        return self._process is not None and self._process.state() != QProcess.NotRunning

    def run(self, project_root, target_path=None):
        if self.is_running():
            return
        pytest_bin = shutil.which("pytest")
        if not pytest_bin:
            self.failedToRun.emit(
                "No se encontró 'pytest' instalado — instalalo con "
                "'pip install pytest' para poder correr los tests desde acá."
            )
            return

        self._project_root = project_root
        fd, self._xml_path = tempfile.mkstemp(suffix=".xml", prefix="tyrannus_tests_")
        os.close(fd)

        args = [
            "-q", "-o", "junit_family=legacy",
            f"--junitxml={self._xml_path}",
        ]
        args.append(target_path if target_path else project_root)

        self._process = QProcess(self)
        self._process.setWorkingDirectory(project_root)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_error)
        self.started.emit()
        self._process.start(pytest_bin, args)

    def _on_error(self, _error):
        if self._process is not None and self._process.state() == QProcess.NotRunning:
            self.failedToRun.emit("No se pudo iniciar pytest.")

    def _on_finished(self, _exit_code, _exit_status):
        stdout = bytes(self._process.readAllStandardOutput()).decode("utf-8", "ignore")
        stderr = bytes(self._process.readAllStandardError()).decode("utf-8", "ignore")
        results = []
        summary = ""
        try:
            if os.path.exists(self._xml_path) and os.path.getsize(self._xml_path) > 0:
                results, summary = self._parse_junit(self._xml_path, self._project_root)
        finally:
            try:
                os.remove(self._xml_path)
            except OSError:
                pass

        if not results:
            # pytest puede terminar sin generar XML útil si no encontró
            # ningún test, o si hubo un error de arranque (ImportError, etc).
            detail = (stdout + "\n" + stderr).strip()
            if "no tests ran" in detail.lower() or "collected 0 items" in detail.lower():
                self.failedToRun.emit("No se encontraron tests en el proyecto.")
            else:
                self.failedToRun.emit(
                    "pytest no devolvió resultados utilizables."
                    + (f"\n\n{detail[-1500:]}" if detail else "")
                )
            return
        self.finished.emit(results, summary)

    @staticmethod
    def _parse_junit(xml_path, project_root):
        tree = ET.parse(xml_path)
        root = tree.getroot()
        results = []
        n_passed = n_failed = n_error = n_skipped = 0
        for testcase in root.iter("testcase"):
            classname = testcase.get("classname", "")
            name = testcase.get("name", "")
            file_attr = testcase.get("file")
            line_attr = testcase.get("line")
            file_rel = file_attr
            line_no = int(line_attr) + 1 if line_attr is not None else None

            failure = testcase.find("failure")
            error = testcase.find("error")
            skipped = testcase.find("skipped")
            if failure is not None:
                status = "failed"
                message = failure.get("message", "") + "\n\n" + (failure.text or "")
                n_failed += 1
            elif error is not None:
                status = "error"
                message = error.get("message", "") + "\n\n" + (error.text or "")
                n_error += 1
            elif skipped is not None:
                status = "skipped"
                message = skipped.get("message", "")
                n_skipped += 1
            else:
                status = "passed"
                message = ""
                n_passed += 1

            # Si el XML no trajo el archivo (p. ej. alguna versión vieja de
            # pytest sin junit_family=legacy aplicado), se intenta sacar la
            # ruta del traceback como último recurso.
            if not file_rel and message:
                m = _TRACEBACK_LINE_RE.findall(message)
                if m:
                    file_rel, maybe_line = m[-1]
                    if line_no is None:
                        line_no = int(maybe_line)

            full_path = None
            if file_rel:
                candidate = os.path.join(project_root, file_rel)
                full_path = candidate if os.path.exists(candidate) else file_rel

            results.append(TestResult(classname, name, full_path, line_no, status, message.strip()))

        testsuite = root.find("testsuite")
        total_time = testsuite.get("time", "?") if testsuite is not None else "?"
        summary = (
            f"{n_passed} pasaron, {n_failed} fallaron, {n_error} con error, "
            f"{n_skipped} omitidos — {total_time}s"
        )
        return results, summary
