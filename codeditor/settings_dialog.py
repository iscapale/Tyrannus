"""
Diálogo de configuración: selector de tema (8 estilos: Oscuro/Monokai,
Claro, Alto contraste, Dracula, Nord, One Dark, Solarized Light y Gruvbox
Dark), selector de fuente monoespaciada (con las que tienen ligaduras
primero si están instaladas), tamaño de letra, y una VISTA PREVIA EN VIVO
que muestra código de ejemplo resaltado con el tema y la fuente elegidos,
actualizándose al instante con cada cambio (antes de presionar Aceptar).
"""
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont, QKeySequence
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QComboBox, QSpinBox, QDialogButtonBox,
    QLabel, QPlainTextEdit, QTabWidget, QWidget, QLineEdit, QPushButton,
    QHBoxLayout, QGroupBox, QApplication, QListWidget, QTableWidget,
    QTableWidgetItem, QKeySequenceEdit, QHeaderView, QMessageBox,
)

from . import theme_manager, ai_settings, free_llm, shortcuts
from .highlighter import PygmentsHighlighter

# Código de ejemplo para la vista previa: toca varias categorías de
# resaltado (palabra clave, docstring, comentario, cadena, número, función,
# clase...) para que se note bien la diferencia entre temas.
_PREVIEW_CODE = (
    '"""Vista previa de ejemplo."""\n'
    "import os\n"
    "\n"
    "\n"
    "class Calculadora:\n"
    '    """Realiza operaciones simples."""\n'
    "\n"
    "    def sumar(self, a, b):\n"
    "        # Suma dos números y devuelve el resultado\n"
    "        total = a + b  # comentario en línea\n"
    "        return total\n"
    "\n"
    "\n"
    'def saludar(nombre="Mundo"):\n'
    '    print(f"Hola, {nombre}! ({42})")\n'
    "    return True\n"
)


class SettingsDialog(QDialog):
    def __init__(self, current_theme_name, current_font_family, current_font_size, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configuración")
        self.setMinimumWidth(480)

        outer_layout = QVBoxLayout(self)
        tabs = QTabWidget(self)
        outer_layout.addWidget(tabs, stretch=1)

        appearance_tab = QWidget(self)
        tabs.addTab(appearance_tab, "Apariencia")
        layout = QVBoxLayout(appearance_tab)
        form = QFormLayout()

        self.theme_combo = QComboBox(self)
        for key, label in theme_manager.theme_names():
            self.theme_combo.addItem(label, userData=key)
        idx = self.theme_combo.findData(current_theme_name)
        if idx >= 0:
            self.theme_combo.setCurrentIndex(idx)
        form.addRow("Tema:", self.theme_combo)

        self.font_combo = QComboBox(self)
        self.font_combo.setEditable(True)
        fonts = theme_manager.available_monospace_fonts()
        self.font_combo.addItems(fonts)
        idx = self.font_combo.findText(current_font_family)
        if idx >= 0:
            self.font_combo.setCurrentIndex(idx)
        elif fonts:
            self.font_combo.insertItem(0, current_font_family)
            self.font_combo.setCurrentIndex(0)
        form.addRow("Fuente:", self.font_combo)

        ligature_installed = any(f in fonts for f in theme_manager.LIGATURE_FONTS)
        hint = QLabel()
        if ligature_installed:
            hint.setText("Se detectaron fuentes con ligaduras instaladas (recomendadas arriba).")
        else:
            hint.setText(
                "No se detectó ninguna fuente con ligaduras (Fira Code, JetBrains Mono...). "
                "Puedes instalar una, p. ej.:\n"
                "sudo apt install fonts-firacode"
            )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #888; font-size: 11px;")
        layout.addLayout(form)
        layout.addWidget(hint)

        form2 = QFormLayout()
        self.size_spin = QSpinBox(self)
        self.size_spin.setRange(8, 32)
        self.size_spin.setValue(current_font_size)
        form2.addRow("Tamaño de letra:", self.size_spin)
        layout.addLayout(form2)

        # --- Vista previa en vivo (tema + fuente + tamaño) ---
        preview_label = QLabel("Vista previa:")
        preview_label.setStyleSheet("font-weight: bold; margin-top: 4px;")
        layout.addWidget(preview_label)

        self.preview = QPlainTextEdit(self)
        self.preview.setReadOnly(True)
        self.preview.setPlainText(_PREVIEW_CODE)
        self.preview.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.preview.setFixedHeight(190)
        self.preview.setFocusPolicy(Qt.NoFocus)
        self.preview.setCursor(Qt.ArrowCursor)
        self.preview.setTextInteractionFlags(Qt.NoTextInteraction)
        layout.addWidget(self.preview)

        self._preview_highlighter = PygmentsHighlighter(
            self.preview.document(),
            filename="vista_previa.py",
            theme=theme_manager.get_theme(current_theme_name),
        )

        # Cualquier cambio (tema, fuente o tamaño) actualiza la vista previa
        # al instante, sin necesidad de presionar Aceptar.
        self.theme_combo.currentIndexChanged.connect(self._update_preview)
        self.font_combo.currentTextChanged.connect(self._update_preview)
        self.size_spin.valueChanged.connect(self._update_preview)

        self._update_preview()

        # --- Pestaña "Copiloto de IA": un único proveedor "personalizado"
        # (un endpoint compatible con OpenAI con una sola clave — p. ej. un
        # router unificado como FreeLLMAPI en localhost, u otro propio).
        # Una sola clave unificada ya da acceso a varios modelos, así que
        # no hace falta configurar proveedores por separado: solo hay que
        # ir agregando a la lista los modelos que se quieran probar. ---
        copilot_tab = QWidget(self)
        tabs.addTab(copilot_tab, "Copiloto de IA")
        self._build_copilot_tab(copilot_tab)

        shortcuts_tab = QWidget(self)
        tabs.addTab(shortcuts_tab, "Atajos de teclado")
        self._build_shortcuts_tab(shortcuts_tab)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer_layout.addWidget(buttons)

    def _build_copilot_tab(self, tab):
        layout = QVBoxLayout(tab)

        intro = QLabel(
            "Esta clave alimenta el Copiloto de IA (Explicar/Corregir "
            "código), 'Generar comentarios de código' y el traductor de "
            "lenguaje natural → bash. No se requiere ningún servicio de "
            "pago. Se guarda solo en este equipo.",
            self,
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #888; font-size: 11px;")
        layout.addWidget(intro)

        custom = ai_settings.load_custom_provider()
        custom_group = QGroupBox(
            "Proveedor personalizado (router unificado compatible con "
            "OpenAI, p. ej. FreeLLMAPI)", tab,
        )
        custom_form = QFormLayout(custom_group)

        self.custom_label_field = QLineEdit(tab)
        self.custom_label_field.setText(custom.get("label", ""))
        self.custom_label_field.setPlaceholderText("FreeLLMAPI")
        custom_form.addRow("Nombre:", self.custom_label_field)

        self.custom_url_field = QLineEdit(tab)
        self.custom_url_field.setText(custom.get("base_url", ""))
        self.custom_url_field.setPlaceholderText(
            "http://localhost:3001/v1/chat/completions"
        )
        self.custom_url_field.setToolTip(
            "La URL completa del endpoint de 'chat completions' (compatible "
            "con el formato de OpenAI). En FreeLLMAPI, normalmente la "
            "dirección donde corre el router + '/v1/chat/completions'."
        )
        custom_form.addRow("URL del endpoint:", self.custom_url_field)

        key_row = QHBoxLayout()
        self.custom_key_field = QLineEdit(tab)
        self.custom_key_field.setEchoMode(QLineEdit.Password)
        self.custom_key_field.setText(custom.get("api_key", ""))
        self.custom_key_field.setToolTip(
            "En FreeLLMAPI: pestaña 'Claves' → 'Clave de API unificada'."
        )
        key_row.addWidget(self.custom_key_field, stretch=1)
        show_key_btn = QPushButton("Mostrar/ocultar", tab)
        show_key_btn.setCheckable(True)
        show_key_btn.toggled.connect(self._toggle_custom_key_visibility)
        key_row.addWidget(show_key_btn)
        custom_form.addRow("Clave de API:", key_row)

        layout.addWidget(custom_group)

        custom_hint = QLabel(
            "Con una clave unificada (p. ej. FreeLLMAPI) ya tienes acceso a "
            "varios modelos con una sola clave: no hace falta configurar "
            "proveedores por separado, solo agregar abajo los modelos que "
            "quieras probar.",
            tab,
        )
        custom_hint.setWordWrap(True)
        custom_hint.setStyleSheet("color: #888; font-size: 11px;")
        layout.addWidget(custom_hint)

        # --- Lista de modelos a probar (en orden) con esa clave unificada,
        # en lugar de un único campo de texto: se van agregando uno por
        # uno y pueden quitarse igual de fácil. ---
        models_group = QGroupBox("Modelos a usar (se prueban en orden)", tab)
        models_layout = QVBoxLayout(models_group)

        self.custom_models_list = QListWidget(tab)
        if custom.get("model"):
            # Solo precarga la lista si de verdad se guardó algo antes; si
            # no, se deja vacía (en vez de rellenarla con 'auto' de una
            # vez) — ese valor por defecto se aplica solo al usarse, no
            # hace falta mostrarlo como si el usuario lo hubiera agregado.
            self.custom_models_list.addItems(free_llm.parse_model_list(custom.get("model")))
        models_layout.addWidget(self.custom_models_list)

        # --- Obtener automáticamente los modelos disponibles con la
        # clave unificada (consulta el endpoint '/models' del router), en
        # vez de tener que saber de memoria o copiar cada identificador a
        # mano. No todos los routers lo soportan: si falla, se puede
        # seguir agregando modelos a mano con el campo de abajo. ---
        fetch_row = QHBoxLayout()
        self.available_models_combo = QComboBox(tab)
        self.available_models_combo.setEnabled(False)
        self.available_models_combo.addItem("(presiona \"Obtener modelos disponibles\")")
        fetch_row.addWidget(self.available_models_combo, stretch=1)
        add_from_combo_btn = QPushButton("Agregar de la lista", tab)
        add_from_combo_btn.clicked.connect(self._add_model_from_combo)
        fetch_row.addWidget(add_from_combo_btn)
        models_layout.addLayout(fetch_row)

        self.fetch_models_btn = QPushButton("Obtener modelos disponibles", tab)
        self.fetch_models_btn.setToolTip(
            "Consulta el endpoint '/models' de tu router (con la URL y la "
            "clave de arriba) y llena la lista de la izquierda con los "
            "identificadores que reporte. Si tu router no implementa ese "
            "endpoint, puedes seguir agregando modelos a mano abajo."
        )
        self.fetch_models_btn.clicked.connect(self._on_fetch_models)
        models_layout.addWidget(self.fetch_models_btn)

        add_row = QHBoxLayout()
        self.new_model_field = QLineEdit(tab)
        self.new_model_field.setPlaceholderText("p. ej. gpt-4o-mini, auto, llama-3.1-70b...")
        self.new_model_field.returnPressed.connect(self._add_custom_model)
        add_row.addWidget(self.new_model_field, stretch=1)
        add_model_btn = QPushButton("Añadir modelo", tab)
        add_model_btn.clicked.connect(self._add_custom_model)
        add_row.addWidget(add_model_btn)
        models_layout.addLayout(add_row)

        remove_model_btn = QPushButton("Quitar modelo seleccionado", tab)
        remove_model_btn.clicked.connect(self._remove_custom_model)
        models_layout.addWidget(remove_model_btn)

        models_hint = QLabel(
            "Revisa la pestaña 'Modelos' de tu router para ver los "
            "identificadores disponibles. Se prueban en el orden de esta "
            "lista hasta que uno responda; si no agregas ninguno, se usa "
            "'auto' (muchos routers unificados lo interpretan como "
            "\"elige tú\").",
            tab,
        )
        models_hint.setWordWrap(True)
        models_hint.setStyleSheet("color: #888; font-size: 11px;")
        models_layout.addWidget(models_hint)

        layout.addWidget(models_group)

        test_row = QHBoxLayout()
        self.test_connection_btn = QPushButton("Probar conexión", tab)
        self.test_connection_btn.clicked.connect(self._on_test_connection)
        test_row.addWidget(self.test_connection_btn)
        test_row.addStretch(1)
        layout.addLayout(test_row)

        self.copilot_status_label = QLabel("", tab)
        self.copilot_status_label.setWordWrap(True)
        layout.addWidget(self.copilot_status_label)
        layout.addStretch(1)

        # Cualquier edición invalida el resultado de la última prueba de
        # conexión (si no, un mensaje de error viejo se queda pegado en
        # pantalla aunque ya se haya corregido el dato).
        editable_fields = [
            self.custom_label_field, self.custom_url_field,
            self.custom_key_field, self.new_model_field,
        ]
        for field in editable_fields:
            field.textChanged.connect(self._clear_test_status)
        self.custom_models_list.model().rowsInserted.connect(self._clear_test_status)
        self.custom_models_list.model().rowsRemoved.connect(self._clear_test_status)

    def _clear_test_status(self):
        self.copilot_status_label.setText("")
        self.copilot_status_label.setStyleSheet("")

    def _toggle_custom_key_visibility(self, checked):
        self.custom_key_field.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)

    def _add_custom_model(self):
        text = self.new_model_field.text().strip()
        if not text:
            return
        existing = [self.custom_models_list.item(i).text()
                    for i in range(self.custom_models_list.count())]
        if text not in existing:
            self.custom_models_list.addItem(text)
        self.new_model_field.clear()

    def _remove_custom_model(self):
        row = self.custom_models_list.currentRow()
        if row >= 0:
            self.custom_models_list.takeItem(row)

    def _on_fetch_models(self):
        """Consulta el endpoint '/models' del router (con la URL y la
        clave escritas arriba, sin necesidad de guardarlas antes) y llena
        el combo de la izquierda con los identificadores que reporte."""
        url = self.custom_url_field.text().strip()
        key = self.custom_key_field.text().strip()
        if not url or not key:
            self.copilot_status_label.setText(
                "✗ Escribe la URL del endpoint y la clave de API antes de "
                "obtener la lista de modelos."
            )
            self.copilot_status_label.setStyleSheet("color: #E57373;")
            return

        self.fetch_models_btn.setEnabled(False)
        self.copilot_status_label.setText("Consultando modelos disponibles...")
        self.copilot_status_label.setStyleSheet("")
        QApplication.processEvents()

        ok, result = free_llm.list_available_models(url, key)

        self.fetch_models_btn.setEnabled(True)
        if ok:
            self.available_models_combo.clear()
            self.available_models_combo.addItems(result)
            self.available_models_combo.setEnabled(True)
            self.copilot_status_label.setText(
                f"✓ Se encontraron {len(result)} modelos disponibles. "
                "Selecciona uno y presiona \"Agregar de la lista\"."
            )
            self.copilot_status_label.setStyleSheet("color: #4CAF50;")
        else:
            self.copilot_status_label.setText(
                f"✗ No se pudo obtener la lista de modelos: {result}"
            )
            self.copilot_status_label.setStyleSheet("color: #E57373;")

    def _add_model_from_combo(self):
        if not self.available_models_combo.isEnabled():
            return
        text = self.available_models_combo.currentText().strip()
        if not text:
            return
        existing = [self.custom_models_list.item(i).text()
                    for i in range(self.custom_models_list.count())]
        if text not in existing:
            self.custom_models_list.addItem(text)
        self._clear_test_status()

    def _custom_models_text(self):
        """Los modelos de la lista, unidos por coma (el formato que espera
        ai_settings.save_custom_provider / free_llm.parse_model_list)."""
        items = [self.custom_models_list.item(i).text()
                 for i in range(self.custom_models_list.count())]
        return ", ".join(items)

    def _on_test_connection(self):
        """Prueba la conexión con lo que esté escrito AHORA mismo en los
        campos (sin necesidad de presionar Aceptar primero), probando en
        orden los modelos de la lista hasta que uno responda."""
        self.test_connection_btn.setEnabled(False)
        self.copilot_status_label.setText("Probando conexión...")
        QApplication.processEvents()

        custom_url = self.custom_url_field.text().strip()
        custom_key = self.custom_key_field.text().strip()
        if custom_url and custom_key:
            ok, message, model_used = free_llm.test_endpoint_models(
                custom_url, custom_key, self._custom_models_text(),
            )
            label = self.custom_label_field.text().strip() or "proveedor personalizado"
            if ok:
                label = f"{label} (modelo: {model_used})"
        else:
            ok, message, label = False, "Escribe la URL del endpoint y la clave de API para poder probarla.", ""

        self.test_connection_btn.setEnabled(True)
        if ok:
            self.copilot_status_label.setText(f"✓ Conexión exitosa con {label}. Respuesta: {message!r}")
            self.copilot_status_label.setStyleSheet("color: #4CAF50;")
        else:
            self.copilot_status_label.setText(f"✗ No se pudo conectar con {label}: {message}")
            self.copilot_status_label.setStyleSheet("color: #E57373;")

    def _build_shortcuts_tab(self, tab):
        layout = QVBoxLayout(tab)
        layout.addWidget(QLabel(
            "Atajos propios de Tyrannus (ejecutar, depurar, tests, búsquedas, IA...). "
            "Los atajos estándar del sistema (Nuevo, Abrir, Guardar, Copiar, Pegar, "
            "Deshacer...) no se muestran acá — quedan con la convención habitual.",
            self,
        ))
        self.shortcuts_table = QTableWidget(len(shortcuts.DEFAULT_SHORTCUTS), 2, self)
        self.shortcuts_table.setHorizontalHeaderLabels(["Acción", "Atajo"])
        self.shortcuts_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.shortcuts_table.verticalHeader().setVisible(False)
        self._shortcut_editors = {}  # action_id -> QKeySequenceEdit
        for row, (action_id, (label, _default)) in enumerate(shortcuts.DEFAULT_SHORTCUTS.items()):
            label_item = QTableWidgetItem(label)
            label_item.setFlags(label_item.flags() & ~Qt.ItemIsEditable)
            self.shortcuts_table.setItem(row, 0, label_item)
            editor = QKeySequenceEdit(QKeySequence(shortcuts.load_shortcut(action_id)), self)
            self.shortcuts_table.setCellWidget(row, 1, editor)
            self._shortcut_editors[action_id] = editor
        layout.addWidget(self.shortcuts_table, stretch=1)

        reset_row = QHBoxLayout()
        reset_all_btn = QPushButton("Restablecer todos a los valores por defecto", self)
        reset_all_btn.clicked.connect(self._reset_all_shortcuts)
        reset_row.addWidget(reset_all_btn)
        reset_row.addStretch(1)
        layout.addLayout(reset_row)

    def _reset_all_shortcuts(self):
        for action_id, editor in self._shortcut_editors.items():
            _label, default = shortcuts.DEFAULT_SHORTCUTS[action_id]
            editor.setKeySequence(QKeySequence(default))

    def _save_shortcuts(self):
        seen = {}
        duplicates = set()
        for action_id, editor in self._shortcut_editors.items():
            text = editor.keySequence().toString()
            shortcuts.save_shortcut(action_id, text)
            if text:
                if text in seen:
                    duplicates.add(text)
                seen[text] = action_id
        if duplicates:
            labels = ", ".join(
                shortcuts.DEFAULT_SHORTCUTS[seen[d]][0] for d in duplicates
            )
            QMessageBox.warning(
                self, "Atajos repetidos",
                f"Más de una acción quedó con el mismo atajo ({', '.join(duplicates)}). "
                f"Puede que no todas funcionen como se espera — revisá: {labels}.",
            )

    def accept(self):
        self._save_shortcuts()
        super().accept()

    def selected_custom_provider(self):
        return (
            self.custom_label_field.text().strip(),
            self.custom_url_field.text().strip(),
            self.custom_key_field.text().strip(),
            self._custom_models_text(),
        )

    def _update_preview(self):
        theme = theme_manager.get_theme(self.theme_combo.currentData())
        family = self.font_combo.currentText().strip() or theme_manager.DEFAULT_FONT_FAMILY
        size = self.size_spin.value()

        font = QFont(family, size)
        font.setStyleHint(QFont.Monospace)
        self.preview.setFont(font)

        self.preview.setStyleSheet(
            f"QPlainTextEdit {{"
            f" background-color: {theme['editor_bg']};"
            f" color: {theme['editor_fg']};"
            f" border: 1px solid {theme['border']};"
            f" padding: 6px;"
            f" }}"
        )
        self._preview_highlighter.set_theme(theme)

    def selected_theme_name(self):
        return self.theme_combo.currentData()

    def selected_font_family(self):
        return self.font_combo.currentText()

    def selected_font_size(self):
        return self.size_spin.value()
