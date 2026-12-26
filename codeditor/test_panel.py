"""Panel 'Pruebas' (Tests) — botón para correr la suite del proyecto
(o solo el archivo actual) y una lista con ✓/✗ junto a cada test;
doble clic en uno salta al archivo y la línea donde está definido."""
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QTreeWidget, QTreeWidgetItem, QTextEdit, QSplitter,
)
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor, QBrush

from .test_runner import TestRunner

_STATUS_ICON = {
    "passed": "✓",
    "failed": "✗",
    "error": "✗",
    "skipped": "○",
}
_STATUS_COLOR = {
    "passed": QColor("#4CAF50"),
    "failed": QColor("#E53935"),
    "error": QColor("#E53935"),
    "skipped": QColor("#999999"),
}


class TestPanel(QWidget):
    jumpRequested = pyqtSignal(str, int)  # (ruta_absoluta, línea 1-indexada)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._runner = TestRunner(self)
        self._runner.started.connect(self._on_started)
        self._runner.finished.connect(self._on_finished)
        self._runner.failedToRun.connect(self._on_failed_to_run)
        self._project_root = None
        self._current_file_getter = None  # callable -> ruta del archivo activo, o None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        buttons_row = QHBoxLayout()
        self.run_all_btn = QPushButton("▶ Correr todos los tests", self)
        self.run_all_btn.clicked.connect(self._run_all)
        buttons_row.addWidget(self.run_all_btn)
        self.run_file_btn = QPushButton("▶ Correr tests de este archivo", self)
        self.run_file_btn.clicked.connect(self._run_current_file)
        buttons_row.addWidget(self.run_file_btn)
        buttons_row.addStretch(1)
        layout.addLayout(buttons_row)

        self.status_label = QLabel("Sin resultados todavía — corré los tests para ver el detalle.", self)
        self.status_label.setStyleSheet("color: #888888;")
        layout.addWidget(self.status_label)

        splitter = QSplitter(Qt.Vertical, self)
        self.tree = QTreeWidget(self)
        self.tree.setHeaderHidden(True)
        self.tree.itemActivated.connect(self._on_item_activated)
        self.tree.itemClicked.connect(self._on_item_activated)
        splitter.addWidget(self.tree)

        self.detail = QTextEdit(self)
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("El detalle (traceback) del test seleccionado aparece acá.")
        splitter.addWidget(self.detail)
        splitter.setSizes([260, 140])
        layout.addWidget(splitter, stretch=1)

    # ------------------------------------------------------------------ #
    def set_project_root(self, project_root):
        self._project_root = project_root

    def set_current_file_getter(self, getter):
        """`getter` es una función sin argumentos que devuelve la ruta del
        archivo actualmente abierto en el editor (o None) — se usa para
        'Correr tests de este archivo' sin que este panel dependa de
        MainWindow directamente."""
        self._current_file_getter = getter

    def is_running(self):
        return self._runner.is_running()

    def _run_all(self):
        if not self._project_root:
            self.status_label.setText("No hay ninguna carpeta de proyecto abierta.")
            return
        self._runner.run(self._project_root)

    def _run_current_file(self):
        if not self._project_root:
            self.status_label.setText("No hay ninguna carpeta de proyecto abierta.")
            return
        current_file = self._current_file_getter() if self._current_file_getter else None
        if not current_file:
            self.status_label.setText("No hay un archivo abierto para correr.")
            return
        self._runner.run(self._project_root, target_path=current_file)

    def _on_started(self):
        self.status_label.setText("Corriendo tests...")
        self.tree.clear()
        self.detail.clear()
        self.run_all_btn.setEnabled(False)
        self.run_file_btn.setEnabled(False)

    def _on_failed_to_run(self, message):
        self.status_label.setText(message.splitlines()[0])
        self.detail.setPlainText(message)
        self.run_all_btn.setEnabled(True)
        self.run_file_btn.setEnabled(True)

    def _on_finished(self, results, summary):
        self.status_label.setText(summary)
        self.tree.clear()

        by_file = {}
        for result in results:
            by_file.setdefault(result.file or "(desconocido)", []).append(result)

        for file_path, file_results in sorted(by_file.items()):
            file_item = QTreeWidgetItem([file_path])
            n_fail = sum(1 for r in file_results if r.status in ("failed", "error"))
            if n_fail:
                file_item.setForeground(0, QBrush(_STATUS_COLOR["failed"]))
            self.tree.addTopLevelItem(file_item)
            for result in file_results:
                label = f"{_STATUS_ICON[result.status]}  {result.full_name}"
                child = QTreeWidgetItem([label])
                child.setForeground(0, QBrush(_STATUS_COLOR[result.status]))
                child.setData(0, Qt.UserRole, result)
                file_item.addChild(child)
            file_item.setExpanded(n_fail > 0)

        self.tree.expandAll() if len(by_file) <= 1 else None
        self.run_all_btn.setEnabled(True)
        self.run_file_btn.setEnabled(True)

    def _on_item_activated(self, item, _column=0):
        result = item.data(0, Qt.UserRole)
        if result is None:
            return
        self.detail.setPlainText(result.message or "(sin detalle — el test pasó)")
        if result.file and result.line:
            self.jumpRequested.emit(result.file, result.line)

    def apply_theme(self, theme):
        bg = theme.get("panel_bg", theme.get("bg", "#1e1e1e"))
        fg = theme.get("panel_fg", theme.get("fg", "#dddddd"))
        self.setStyleSheet(
            f"QWidget {{ background-color: {bg}; color: {fg}; }}"
            f"QTreeWidget {{ background-color: {bg}; color: {fg}; }}"
            f"QTextEdit {{ background-color: {bg}; color: {fg}; }}"
        )
