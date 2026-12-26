"""
Panel 'Outline': lista de clases/funciones/métodos del archivo actual
(ver outline.py), para saltar rápido en archivos largos sin tener que
hacer scroll o buscar a mano. Se actualiza solo al cambiar de pestaña o
dejar de escribir un momento (igual que el linter, con un pequeño
debounce)."""
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QIcon

_KIND_PREFIX = {"class": "🅲 ", "function": "ƒ ", "method": "ƒ "}


class OutlinePanel(QWidget):
    jumpRequested = pyqtSignal(int)  # línea 1-indexada

    def __init__(self, parent=None, theme=None):
        super().__init__(parent)
        self._theme = theme or {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)
        layout.addWidget(QLabel("Símbolos del archivo actual:"))
        self._tree = QTreeWidget(self)
        self._tree.setHeaderHidden(True)
        self._tree.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self._tree)
        self._empty_label = QLabel(
            "(sin funciones ni clases detectadas en este archivo)", self
        )
        self._empty_label.setWordWrap(True)
        layout.addWidget(self._empty_label)
        self.apply_theme(self._theme)

    def apply_theme(self, theme):
        self._theme = theme
        fg = theme.get("editor_fg", "#F8F8F2")
        self.setStyleSheet(f"QLabel {{ color: {fg}; }}")

    def set_outline(self, nodes):
        self._tree.clear()
        self._add_nodes(self._tree.invisibleRootItem(), nodes)
        self._tree.expandAll()
        self._empty_label.setVisible(not nodes)
        self._tree.setVisible(bool(nodes))

    def _add_nodes(self, parent_item, nodes):
        for node in nodes:
            prefix = _KIND_PREFIX.get(node["kind"], "")
            item = QTreeWidgetItem([f"{prefix}{node['name']}"])
            item.setData(0, Qt.UserRole, node["line"])
            parent_item.addChild(item)
            self._add_nodes(item, node.get("children", []))

    def _on_item_clicked(self, item, _col):
        line = item.data(0, Qt.UserRole)
        if line:
            self.jumpRequested.emit(line)
