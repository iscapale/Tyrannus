"""Panel dock con el diagrama de flujo (Graphviz) de la función activa,
generado en un hilo aparte para no congelar la interfaz, con zoom simple y
exportación a PNG."""
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QPushButton, QLabel,
    QScrollArea, QFileDialog
)
from PyQt5.QtGui import QPixmap
from PyQt5.QtCore import Qt, QThread, pyqtSignal

from .flowchart import build_flowchart, render_png_bytes, list_functions, FlowchartError
from .flowchart_generic import (
    build_flowchart_generic, list_functions_generic, GENERIC_FLOWCHART_EXTS,
)

# Extensiones Python: diagrama "de verdad" basado en el AST.
_PYTHON_EXTS = (".py", ".pyw")


class _FlowchartWorker(QThread):
    done = pyqtSignal(bytes, str)     # png_bytes, "" si ok
    failed = pyqtSignal(str)          # mensaje de error

    def __init__(self, code, function_name, is_generic, parent=None):
        super().__init__(parent)
        self.code = code
        self.function_name = function_name
        self.is_generic = is_generic

    def run(self):
        try:
            if self.is_generic:
                dot = build_flowchart_generic(self.code, self.function_name)
            else:
                dot = build_flowchart(self.code, self.function_name)
            png_bytes = render_png_bytes(dot)
            self.done.emit(png_bytes, "")
        except FlowchartError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Error inesperado generando el diagrama: {exc}")


class FlowchartPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._worker = None
        self._png_bytes = None
        self._base_pixmap = None
        self._zoom = 1.0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)

        controls = QHBoxLayout()
        self.function_combo = QComboBox(self)
        controls.addWidget(self.function_combo, stretch=1)

        self.generate_btn = QPushButton("Generar", self)
        controls.addWidget(self.generate_btn)

        zoom_out_btn = QPushButton("−", self)
        zoom_out_btn.setFixedWidth(28)
        zoom_out_btn.clicked.connect(lambda: self._set_zoom(self._zoom / 1.25))
        controls.addWidget(zoom_out_btn)

        zoom_in_btn = QPushButton("+", self)
        zoom_in_btn.setFixedWidth(28)
        zoom_in_btn.clicked.connect(lambda: self._set_zoom(self._zoom * 1.25))
        controls.addWidget(zoom_in_btn)

        self.export_btn = QPushButton("Exportar PNG...", self)
        self.export_btn.setEnabled(False)
        controls.addWidget(self.export_btn)

        layout.addLayout(controls)

        self.status_label = QLabel("Elige una función y presiona Generar.", self)
        self.status_label.setStyleSheet("color: #75715E;")
        layout.addWidget(self.status_label)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.image_label = QLabel(self)
        self.image_label.setAlignment(Qt.AlignCenter)
        self.scroll.setWidget(self.image_label)
        layout.addWidget(self.scroll, stretch=1)

        self.generate_btn.clicked.connect(self._on_generate_clicked)
        self.export_btn.clicked.connect(self._on_export_clicked)

        self._on_generate = None  # callback que debe devolver (code, ext) del editor activo
        self._current_is_generic = False

    def set_generate_callback(self, callback):
        """`callback()` debe devolver (código_fuente, extensión) del editor
        activo, o None si no hay nada que graficar."""
        self._on_generate = callback

    def refresh_function_list(self, code, ext=".py"):
        self.function_combo.clear()
        ext = (ext or "").lower()
        try:
            if ext in _PYTHON_EXTS:
                names = list_functions(code)
            elif ext in GENERIC_FLOWCHART_EXTS:
                names = list_functions_generic(code)
            else:
                names = []
        except SyntaxError:
            names = []
        except Exception:
            names = []
        self.function_combo.addItem("(módulo completo)")
        self.function_combo.addItems(names)

    def _on_generate_clicked(self):
        if self._on_generate is None:
            return
        result = self._on_generate()
        if result is None:
            return
        code, ext = result
        ext = (ext or "").lower()
        is_generic = ext in GENERIC_FLOWCHART_EXTS
        function_name = self.function_combo.currentText()
        if function_name == "(módulo completo)" or not function_name:
            function_name = None

        self.generate_btn.setEnabled(False)
        self.status_label.setText("Generando diagrama...")
        if is_generic:
            self.status_label.setText(
                "Generando diagrama (modo genérico, aproximado — ver limitaciones en el README)..."
            )

        worker = _FlowchartWorker(code, function_name, is_generic, self)
        worker.done.connect(self._on_worker_done)
        worker.failed.connect(self._on_worker_failed)
        self._worker = worker
        worker.start()

    def _on_worker_done(self, png_bytes, _unused):
        self.generate_btn.setEnabled(True)
        self._png_bytes = png_bytes
        pixmap = QPixmap()
        pixmap.loadFromData(png_bytes, "PNG")
        self._base_pixmap = pixmap
        self._zoom = 1.0
        self._apply_zoom()
        self.export_btn.setEnabled(True)
        self.status_label.setText("Diagrama generado.")

    def _on_worker_failed(self, message):
        self.generate_btn.setEnabled(True)
        self.status_label.setText(message)

    def _set_zoom(self, zoom):
        self._zoom = max(0.2, min(zoom, 5.0))
        self._apply_zoom()

    def _apply_zoom(self):
        if self._base_pixmap is None:
            return
        size = self._base_pixmap.size() * self._zoom
        scaled = self._base_pixmap.scaled(
            size, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.image_label.setPixmap(scaled)

    def _on_export_clicked(self):
        if not self._png_bytes:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Exportar diagrama como PNG", "diagrama.png", "PNG (*.png)")
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        try:
            with open(path, "wb") as fh:
                fh.write(self._png_bytes)
            self.status_label.setText(f"Exportado a {path}")
        except Exception as exc:
            self.status_label.setText(f"No se pudo exportar: {exc}")
