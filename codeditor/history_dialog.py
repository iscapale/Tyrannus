"""Diálogo 'Historial de versiones': lista los snapshots guardados de un
archivo (uno se crea automáticamente antes de cada guardado/autoguardado
que lo sobrescribe) con una vista previa, y permite restaurar uno."""
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QPlainTextEdit,
    QPushButton, QLabel, QSplitter
)
from PyQt5.QtCore import Qt

from . import history


class VersionHistoryDialog(QDialog):
    def __init__(self, file_path, current_content, parent=None):
        super().__init__(parent)
        self.file_path = file_path
        self.current_content = current_content
        self.chosen_content = None

        self.setWindowTitle(f"Historial de versiones — {file_path}")
        self.resize(800, 500)

        layout = QVBoxLayout(self)

        splitter = QSplitter(Qt.Horizontal, self)

        self.list = QListWidget(splitter)
        self.snapshots = history.list_snapshots(file_path)
        for label, path, size in self.snapshots:
            self.list.addItem(f"{label}  ({size} bytes)")
        self.list.currentRowChanged.connect(self._show_preview)

        self.preview = QPlainTextEdit(splitter)
        self.preview.setReadOnly(True)
        self.preview.setStyleSheet("font-family: monospace;")

        splitter.addWidget(self.list)
        splitter.addWidget(self.preview)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, stretch=1)

        if not self.snapshots:
            self.preview.setPlainText(
                "Todavía no hay versiones guardadas de este archivo.\n"
                "Se crea una automáticamente cada vez que lo sobrescribes "
                "(al guardar o por autoguardado)."
            )

        buttons = QHBoxLayout()
        buttons.addWidget(QLabel(
            "Selecciona una versión para verla. 'Restaurar' reemplaza el "
            "contenido actual del editor (puedes deshacer con Ctrl+Z)."
        ))
        buttons.addStretch()
        self.restore_btn = QPushButton("Restaurar esta versión", self)
        self.restore_btn.setEnabled(False)
        self.restore_btn.clicked.connect(self._restore)
        buttons.addWidget(self.restore_btn)
        close_btn = QPushButton("Cerrar", self)
        close_btn.clicked.connect(self.reject)
        buttons.addWidget(close_btn)
        layout.addLayout(buttons)

        if self.snapshots:
            self.list.setCurrentRow(0)

    def _show_preview(self, row):
        if row < 0 or row >= len(self.snapshots):
            self.restore_btn.setEnabled(False)
            return
        _, path, _ = self.snapshots[row]
        self.preview.setPlainText(history.read_snapshot(path))
        self.restore_btn.setEnabled(True)

    def _restore(self):
        row = self.list.currentRow()
        if row < 0 or row >= len(self.snapshots):
            return
        _, path, _ = self.snapshots[row]
        self.chosen_content = history.read_snapshot(path)
        self.accept()
