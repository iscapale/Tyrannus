"""
Paleta de comandos (Ctrl+Shift+P, como VSCode/Sublime) y buscador de
archivos del proyecto (Ctrl+P, "Goto Anything" de Sublime).
Ambas comparten el mismo widget base: un cuadro de texto + lista filtrada
en vivo con coincidencia difusa.
"""
import os

from PyQt5.QtWidgets import QDialog, QVBoxLayout, QLineEdit, QListWidget, QListWidgetItem
from PyQt5.QtCore import Qt, QEvent

from .fuzzy import fuzzy_filter

_IGNORED_DIRS = {"__pycache__", ".git", "node_modules", ".venv", "venv", ".idea"}


class _FuzzyPickerDialog(QDialog):
    """Base: cuadro de búsqueda + lista, con navegación por teclado."""

    def __init__(self, placeholder, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        self.setMinimumWidth(480)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.input = QLineEdit(self)
        self.input.setPlaceholderText(placeholder)
        self.input.textChanged.connect(self._refresh)
        self.input.installEventFilter(self)
        layout.addWidget(self.input)

        self.list = QListWidget(self)
        self.list.itemActivated.connect(self._activate_current)
        layout.addWidget(self.list)

        self._all_items = []  # lista de (texto_a_buscar, dato)
        self._refresh()

    def set_items(self, items):
        """items: lista de (texto_mostrado, dato_asociado)."""
        self._all_items = items
        self._refresh()

    def _refresh(self):
        query = self.input.text()
        labels_to_data = {label: data for label, data in self._all_items}
        matched = fuzzy_filter(query, list(labels_to_data.keys()), key=lambda s: s, limit=200)
        self.list.clear()
        for label in matched:
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, labels_to_data[label])
            self.list.addItem(item)
        if self.list.count() > 0:
            self.list.setCurrentRow(0)

    def _activate_current(self, item=None):
        item = item or self.list.currentItem()
        if item is not None:
            self.accepted_data = item.data(Qt.UserRole)
            self.accept()

    def eventFilter(self, obj, event):
        if obj is self.input and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Down:
                self.list.setCurrentRow(min(self.list.currentRow() + 1, self.list.count() - 1))
                return True
            if event.key() == Qt.Key_Up:
                self.list.setCurrentRow(max(self.list.currentRow() - 1, 0))
                return True
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                self._activate_current()
                return True
            if event.key() == Qt.Key_Escape:
                self.reject()
                return True
        return super().eventFilter(obj, event)

    def exec_and_get(self):
        """Centra el diálogo sobre la ventana padre, lo ejecuta, y devuelve
        el dato asociado al ítem elegido, o None si se canceló."""
        self.accepted_data = None
        if self.parent() is not None:
            parent_geo = self.parent().geometry()
            x = parent_geo.x() + (parent_geo.width() - self.width()) // 2
            y = parent_geo.y() + 100
            self.move(x, y)
        self.input.setFocus()
        result = self.exec_()
        if result == QDialog.Accepted:
            return self.accepted_data
        return None


def show_command_palette(parent, commands):
    """commands: lista de (etiqueta, callback_sin_argumentos).
    Ejecuta el comando elegido; no devuelve nada."""
    dialog = _FuzzyPickerDialog("Escribe un comando...", parent)
    dialog.setWindowTitle("Paleta de comandos")
    dialog.set_items([(label, callback) for label, callback in commands])
    callback = dialog.exec_and_get()
    if callback is not None:
        callback()


def show_quick_open(parent, project_root):
    """Busca archivos dentro de project_root (recursivo, ignorando carpetas
    ruidosas) y devuelve la ruta absoluta elegida, o None."""
    if not project_root or not os.path.isdir(project_root):
        return None

    files = []
    for dirpath, dirnames, filenames in os.walk(project_root):
        dirnames[:] = [d for d in dirnames if d not in _IGNORED_DIRS]
        for name in filenames:
            full_path = os.path.join(dirpath, name)
            rel_path = os.path.relpath(full_path, project_root)
            files.append((rel_path, full_path))
        if len(files) > 5000:
            break  # proyectos enormes: no bloquear la UI indefinidamente

    dialog = _FuzzyPickerDialog("Ir a archivo...", parent)
    dialog.setWindowTitle("Ir a archivo")
    dialog.set_items(files)
    return dialog.exec_and_get()
