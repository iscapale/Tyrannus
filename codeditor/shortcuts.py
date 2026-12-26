"""Registro de atajos de teclado REASIGNABLES del editor, persistidos con
QSettings (misma base que theme_manager, para no duplicar la
configuración del programa). Las acciones "estándar" del sistema
operativo (Nuevo, Abrir, Guardar, Copiar, Pegar, Deshacer/Rehacer, etc.,
las que usan QKeySequence.StandardKey) quedan FUERA de este registro a
propósito — se las deja con la convención del sistema operativo para no
generar confusión; esta pantalla cubre los atajos propios de Tyrannus
(ejecutar, depurar, tests, búsquedas, IA, etc.)."""
from PyQt5.QtCore import QSettings

from .theme_manager import ORG_NAME, APP_NAME

_SETTINGS_PREFIX = "shortcuts/"

# id -> (etiqueta en español, atajo por default) — el id es estable y no
# se traduce ni se muestra; la etiqueta sí se muestra en Configuración.
DEFAULT_SHORTCUTS = {
    "new_in_project": ("Nuevo archivo en el proyecto...", "Ctrl+Alt+N"),
    "reload_file": ("Recargar archivo actual", "Ctrl+Alt+R"),
    "deselect": ("Deseleccionar", "Ctrl+Shift+Escape"),
    "paste_plain": ("Pegar sin formato", "Ctrl+Shift+V"),
    "select_next_occurrence": ("Seleccionar siguiente ocurrencia (Ctrl+D)", "Ctrl+D"),
    "format_document": ("Formatear documento", "Ctrl+Alt+F"),
    "run_file": ("Ejecutar archivo actual / Continuar depuración", "F5"),
    "start_debug": ("Iniciar depuración", "F6"),
    "toggle_breakpoint": ("Poner/quitar breakpoint en esta línea", "F9"),
    "step_over": ("Depurar: Step over", "F10"),
    "step_into": ("Depurar: Step into", "F11"),
    "step_out": ("Depurar: Step out", "Shift+F11"),
    "stop_debug": ("Detener depuración", "Shift+F5"),
    "run_all_tests": ("Correr todos los tests del proyecto", "Ctrl+Shift+T"),
    "version_history": ("Historial de versiones...", "Ctrl+Alt+H"),
    "generate_comments": ("Generar comentarios de código (IA)", "Ctrl+Alt+D"),
    "add_comment": ("Agregar comentario sobre la selección...", "Ctrl+Alt+M"),
    "copilot_explain": ("Explicar código (IA)", "Ctrl+Alt+E"),
    "copilot_fix": ("Corregir código (IA)", "Ctrl+Alt+C"),
    "quick_open": ("Ir a archivo... (Quick Open)", "Ctrl+P"),
    "global_search": ("Buscar en el proyecto...", "Ctrl+Shift+F"),
    "semantic_search": ("Búsqueda semántica...", "Ctrl+Alt+S"),
    "command_palette": ("Paleta de comandos...", "Ctrl+Shift+P"),
}


def _settings():
    return QSettings(ORG_NAME, APP_NAME)


def load_shortcut(action_id):
    """Atajo EFECTIVO (reasignado por el usuario, o el default si nunca
    lo tocó) de `action_id`, como string listo para QKeySequence(...)."""
    _, default = DEFAULT_SHORTCUTS.get(action_id, (None, ""))
    return _settings().value(_SETTINGS_PREFIX + action_id, default)


def save_shortcut(action_id, key_sequence_str):
    _settings().setValue(_SETTINGS_PREFIX + action_id, key_sequence_str)


def reset_shortcut(action_id):
    _settings().remove(_SETTINGS_PREFIX + action_id)


def reset_all_shortcuts():
    for action_id in DEFAULT_SHORTCUTS:
        reset_shortcut(action_id)


def load_all_shortcuts():
    """dict action_id -> atajo_efectivo, ya resuelto (default vs.
    reasignado), para las pantallas que necesitan mostrarlos todos."""
    return {action_id: load_shortcut(action_id) for action_id in DEFAULT_SHORTCUTS}
