"""Panel 'Línea de tiempo': una barra deslizante, tipo línea de tiempo de
video, para viajar a cualquier instante anterior de la edición del archivo
activo — sin perder nunca los tramos "descartados": si te devuelves a un
punto anterior y sigues editando desde ahí, las instantáneas que habías
superado NO se borran, solo quedan más atrás en la misma línea de tiempo,
y puedes volver a verlas deslizando hasta ese punto de nuevo.

Vive solo en memoria durante esta sesión (se pierde al cerrar la pestaña o
el editor) — es un historial fino, de alta resolución (cada pocos
segundos), no un reemplazo de "Historial de versiones..." (que sí persiste
en disco entre sesiones, pero solo guarda una copia por cada vez que
guardas el archivo)."""
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QSlider, QPushButton
from PyQt5.QtCore import Qt


class TimelinePanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._editor = None

        layout = QVBoxLayout(self)
        self.info_label = QLabel("Abre o crea un archivo para ver su línea de tiempo.")
        self.info_label.setWordWrap(True)
        layout.addWidget(self.info_label)

        row = QHBoxLayout()
        self.slider = QSlider(Qt.Horizontal, self)
        self.slider.setMinimum(0)
        self.slider.setMaximum(0)
        self.slider.valueChanged.connect(self._on_slider_moved)
        row.addWidget(self.slider)

        self.live_button = QPushButton("Ir al presente", self)
        self.live_button.setToolTip("Vuelve a la instantánea más reciente (el 'ahora').")
        self.live_button.clicked.connect(self._go_live)
        row.addWidget(self.live_button)
        layout.addLayout(row)

        self._set_enabled(False)

    def _set_enabled(self, enabled):
        self.slider.setEnabled(enabled)
        self.live_button.setEnabled(enabled)

    def set_editor(self, editor):
        """Vincula el panel a `editor` (la pestaña activa), o a ninguno si
        `editor` es None (p. ej. no hay pestañas abiertas)."""
        if self._editor is not None:
            try:
                self._editor.timelineUpdated.disconnect(self._refresh)
            except Exception:
                pass
        self._editor = editor
        if editor is None:
            self.info_label.setText("Abre o crea un archivo para ver su línea de tiempo.")
            self.slider.blockSignals(True)
            self.slider.setMaximum(0)
            self.slider.blockSignals(False)
            self._set_enabled(False)
            return
        editor.timelineUpdated.connect(self._refresh)
        self._refresh()

    def _refresh(self):
        if self._editor is None:
            return
        count = self._editor.timeline_count()
        if count <= 1:
            self.info_label.setText(
                "Todavía no hay suficientes instantáneas de este archivo "
                "(se van tomando cada pocos segundos mientras editas)."
            )
            self.slider.blockSignals(True)
            self.slider.setMaximum(0)
            self.slider.blockSignals(False)
            self._set_enabled(False)
            return

        self._set_enabled(True)
        following_live = self._editor.timeline_view_index() is None
        self.slider.blockSignals(True)
        self.slider.setMaximum(count - 1)
        if following_live:
            self.slider.setValue(count - 1)
        self.slider.blockSignals(False)
        self._update_label()

    def _update_label(self):
        if self._editor is None:
            return
        idx = self.slider.value()
        label = self._editor.timeline_label(idx)
        total = self._editor.timeline_count()
        viewing_past = self._editor.timeline_view_index() is not None
        suffix = "  —  viendo un punto anterior" if viewing_past else "  —  presente"
        self.info_label.setText(f"Instantánea {idx + 1} de {total} ({label}){suffix}")

    def _on_slider_moved(self, value):
        if self._editor is None:
            return
        self._editor.timeline_preview(value)
        self._update_label()

    def _go_live(self):
        if self._editor is None:
            return
        self._editor.timeline_go_live()
        count = self._editor.timeline_count()
        self.slider.blockSignals(True)
        self.slider.setValue(max(count - 1, 0))
        self.slider.blockSignals(False)
        self._update_label()
