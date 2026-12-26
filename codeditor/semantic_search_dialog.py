"""Diálogo de 'Búsqueda semántica': el usuario escribe en lenguaje natural
qué está buscando ("la función que valida el correo") y se le muestran las
funciones/métodos/clases del proyecto más relacionadas, encontradas por
`semantic_search.py` (puntaje léxico offline + re-ranking con IA si hay una
clave gratuita configurada)."""
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QDialog, QVBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QLabel

from . import semantic_search


class SemanticSearchDialog(QDialog):
    def __init__(self, project_root, parent=None):
        super().__init__(parent)
        self.project_root = project_root
        self.chosen = None  # (ruta_completa, numero_de_linea)

        self.setWindowTitle("Búsqueda semántica")
        self.resize(760, 480)

        layout = QVBoxLayout(self)

        intro = QLabel(
            "Describe lo que buscas con tus propias palabras (no hace falta que "
            "coincida con el nombre exacto), p. ej. \"la función que valida el "
            "correo\" o \"donde se ordena la lista de usuarios\"."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.input = QLineEdit(self)
        self.input.setPlaceholderText("¿Qué estás buscando?")
        self.input.returnPressed.connect(self._search)
        layout.addWidget(self.input)

        self.status = QLabel("Escribe y presiona Enter para buscar.")
        self.status.setStyleSheet("color: #75715E;")
        layout.addWidget(self.status)

        self.results = QListWidget(self)
        self.results.itemActivated.connect(self._activate)
        layout.addWidget(self.results)

    def _search(self):
        query = self.input.text().strip()
        self.results.clear()
        if not query:
            self.status.setText("Escribe algo para buscar.")
            return
        if not self.project_root:
            self.status.setText("No hay una carpeta de proyecto abierta para indexar.")
            return

        self.status.setText("Buscando...")
        self.repaint()

        matches, used_ai = semantic_search.search(self.project_root, query)

        if not matches:
            self.status.setText(
                "Sin resultados relacionados. Intenta describirlo con otras palabras."
            )
            return

        for sym in matches:
            doc_first_line = (sym["docstring"].strip().splitlines() or [""])[0]
            label = f"{sym['kind']} `{sym['signature']}`  —  {sym['rel_path']}:{sym['line']}"
            if doc_first_line:
                label += f"\n    {doc_first_line[:140]}"
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, (sym["file"], sym["line"]))
            self.results.addItem(item)

        motor = "reordenado con IA" if used_ai else "solo offline (por palabras clave)"
        self.status.setText(f"{len(matches)} resultado(s) — {motor}")

    def _activate(self, item):
        self.chosen = item.data(Qt.UserRole)
        self.accept()

    @staticmethod
    def run(parent, project_root):
        dialog = SemanticSearchDialog(project_root, parent)
        if dialog.exec_() == QDialog.Accepted:
            return dialog.chosen
        return None
