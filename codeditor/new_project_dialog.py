"""Diálogo 'Nuevo proyecto desde plantilla' — elegí un framework
(Flask, Django, FastAPI, Node+Express, React, CLI de Python, ciencia de
datos), un nombre, y dónde crearlo; genera la estructura inicial lista
para abrir."""
import os

from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QComboBox, QLineEdit, QPushButton,
    QHBoxLayout, QDialogButtonBox, QFileDialog, QLabel, QMessageBox,
)

from . import project_templates


class NewProjectDialog(QDialog):
    def __init__(self, default_parent_dir, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Nuevo proyecto desde plantilla")
        self.setMinimumWidth(460)
        self._default_parent_dir = default_parent_dir or os.path.expanduser("~")
        self.result_path = None

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.template_combo = QComboBox(self)
        for template_id, label in project_templates.template_choices():
            self.template_combo.addItem(label, userData=template_id)
        form.addRow("Plantilla:", self.template_combo)

        self.name_input = QLineEdit(self)
        self.name_input.setPlaceholderText("Mi Proyecto")
        self.name_input.textChanged.connect(self._suggest_folder_name)
        form.addRow("Nombre del proyecto:", self.name_input)

        folder_row = QHBoxLayout()
        self.folder_input = QLineEdit(self)
        self.folder_input.setPlaceholderText("Carpeta donde crear el proyecto (vacía o nueva)")
        folder_row.addWidget(self.folder_input, stretch=1)
        browse_btn = QPushButton("Elegir...", self)
        browse_btn.clicked.connect(self._browse_folder)
        folder_row.addWidget(browse_btn)
        form.addRow("Carpeta:", folder_row)

        layout.addLayout(form)

        self.hint_label = QLabel(self)
        self.hint_label.setWordWrap(True)
        self.hint_label.setStyleSheet("color: #888888;")
        layout.addWidget(self.hint_label)
        self.template_combo.currentIndexChanged.connect(self._update_hint)
        self._update_hint()

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _update_hint(self):
        self.hint_label.setText(
            "Se va a generar la estructura inicial del proyecto (archivos y "
            "carpetas) — después hay que instalar las dependencias (pip/npm) "
            "indicadas en su requirements.txt o package.json."
        )

    def _suggest_folder_name(self, text):
        if not self.folder_input.text() or getattr(self, "_folder_was_auto", True):
            slug = text.strip().lower().replace(" ", "-") or "mi-proyecto"
            self.folder_input.setText(os.path.join(self._default_parent_dir, slug))
            self._folder_was_auto = True

    def _browse_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Elegir carpeta", self._default_parent_dir)
        if path:
            self.folder_input.setText(path)
            self._folder_was_auto = False

    def _on_accept(self):
        name = self.name_input.text().strip()
        folder = self.folder_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Falta el nombre", "Poné un nombre para el proyecto.")
            return
        if not folder:
            QMessageBox.warning(self, "Falta la carpeta", "Elegí dónde crear el proyecto.")
            return
        template_id = self.template_combo.currentData()
        try:
            project_templates.generate_project(template_id, folder, name)
        except project_templates.TemplateExistsError as exc:
            QMessageBox.warning(self, "La carpeta no está vacía", str(exc))
            return
        except OSError as exc:
            QMessageBox.critical(self, "No se pudo crear el proyecto", str(exc))
            return
        self.result_path = folder
        self.accept()
