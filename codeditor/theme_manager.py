"""
Sistema de temas visuales: paleta de colores para la UI + paleta de sintaxis,
persistencia de la elección del usuario (tema, fuente, tamaño) con QSettings,
y utilidades para detectar fuentes monoespaciadas con soporte de ligaduras
instaladas en el sistema (Fira Code, JetBrains Mono).
"""
from PyQt5.QtCore import QSettings
from PyQt5.QtGui import QFontDatabase

ORG_NAME = "Tyrannus"
APP_NAME = "Tyrannus"

# El programa se llamó "CodEditor" antes de llamarse Tyrannus — sin esto,
# cambiar el nombre haría que QSettings mirara en otra carpeta de
# configuración y el usuario "perdiera" (en realidad solo quedarían sin
# usar) su tema, su sesión guardada y sus claves de IA ya configuradas.
_OLD_ORG_NAME = "CodEditor"
_OLD_APP_NAME = "CodEditor"
_MIGRATED_KEY = "_migrated_from_codeditor_v1"

# Fuentes monoespaciadas con ligaduras conocidas, en orden de preferencia.
LIGATURE_FONTS = ["Fira Code", "JetBrains Mono", "Cascadia Code", "Victor Mono"]

THEMES = {
    "dark": {
        "label": "Oscuro",
        "editor_bg": "#272822", "editor_fg": "#F8F8F2",
        "line_number_bg": "#2F3129", "line_number_fg": "#75715E",
        "current_line_bg": "#3E3D32", "selection_bg": "#49483E",
        "sidebar_bg": "#1E1F1C", "sidebar_fg": "#F8F8F2",
        "sidebar_selected_bg": "#49483E",
        "tab_bg": "#1E1F1C", "tab_fg": "#A6A6A6",
        "tab_selected_bg": "#272822", "tab_selected_fg": "#F8F8F2",
        "dock_title_bg": "#1E1F1C", "border": "#000000",
        "terminal_bg": "#1D1E19", "terminal_fg": "#C8C8C8",
        "terminal_input_fg": "#A6E22E",
        "button_bg": "#49483E", "button_hover_bg": "#5A594D",
        "statusbar_bg": "#1E1F1C", "statusbar_fg": "#A6A6A6",
        "error_color": "#F92672", "warning_color": "#E6DB74",
        "syntax": {
            "keyword": ("#F92672", True),
            "keyword_constant": ("#AE81FF", False),
            "builtin": ("#66D9EF", False),
            "function": ("#A6E22E", False),
            "class": ("#A6E22E", True),
            "string": ("#E6DB74", False),
            "number": ("#AE81FF", False),
            "operator": ("#F92672", False),
            "comment": ("#75715E", False),
            "punctuation": ("#F8F8F2", False),
            "text": ("#F8F8F2", False),
        },
    },
    "light": {
        "label": "Claro",
        "editor_bg": "#FFFFFF", "editor_fg": "#1E1E1E",
        "line_number_bg": "#F0F0F0", "line_number_fg": "#9A9A9A",
        "current_line_bg": "#EDEDED", "selection_bg": "#CCE4FF",
        "sidebar_bg": "#F3F3F3", "sidebar_fg": "#1E1E1E",
        "sidebar_selected_bg": "#D6E8FF",
        "tab_bg": "#E4E4E4", "tab_fg": "#555555",
        "tab_selected_bg": "#FFFFFF", "tab_selected_fg": "#1E1E1E",
        "dock_title_bg": "#E8E8E8", "border": "#C8C8C8",
        "terminal_bg": "#FFFFFF", "terminal_fg": "#1E1E1E",
        "terminal_input_fg": "#0B6E2E",
        "button_bg": "#E0E0E0", "button_hover_bg": "#D0D0D0",
        "statusbar_bg": "#E8E8E8", "statusbar_fg": "#444444",
        "error_color": "#C1272D", "warning_color": "#9A6700",
        "syntax": {
            "keyword": ("#AF00DB", True),
            "keyword_constant": ("#0000FF", False),
            "builtin": ("#267F99", False),
            "function": ("#795E26", False),
            "class": ("#267F99", True),
            "string": ("#A31515", False),
            "number": ("#098658", False),
            "operator": ("#1E1E1E", False),
            "comment": ("#008000", False),
            "punctuation": ("#1E1E1E", False),
            "text": ("#1E1E1E", False),
        },
    },
    "high_contrast": {
        "label": "Alto contraste",
        "editor_bg": "#000000", "editor_fg": "#FFFFFF",
        "line_number_bg": "#000000", "line_number_fg": "#FFFF00",
        "current_line_bg": "#1A1A1A", "selection_bg": "#004C99",
        "sidebar_bg": "#000000", "sidebar_fg": "#FFFFFF",
        "sidebar_selected_bg": "#004C99",
        "tab_bg": "#000000", "tab_fg": "#FFFFFF",
        "tab_selected_bg": "#000000", "tab_selected_fg": "#FFFF00",
        "dock_title_bg": "#000000", "border": "#FFFFFF",
        "terminal_bg": "#000000", "terminal_fg": "#FFFFFF",
        "terminal_input_fg": "#00FF00",
        "button_bg": "#1A1A1A", "button_hover_bg": "#333333",
        "statusbar_bg": "#000000", "statusbar_fg": "#FFFFFF",
        "error_color": "#FF5555", "warning_color": "#F1FA8C",
        "syntax": {
            "keyword": ("#FF79C6", True),
            "keyword_constant": ("#BD93F9", False),
            "builtin": ("#8BE9FD", False),
            "function": ("#50FA7B", False),
            "class": ("#50FA7B", True),
            "string": ("#F1FA8C", False),
            "number": ("#BD93F9", False),
            "operator": ("#FF79C6", False),
            "comment": ("#FFFFFF", False),
            "punctuation": ("#FFFFFF", False),
            "text": ("#FFFFFF", False),
        },
    },
    "dracula": {
        "label": "Dracula",
        "editor_bg": "#282A36", "editor_fg": "#F8F8F2",
        "line_number_bg": "#21222C", "line_number_fg": "#6272A4",
        "current_line_bg": "#44475A", "selection_bg": "#44475A",
        "sidebar_bg": "#21222C", "sidebar_fg": "#F8F8F2",
        "sidebar_selected_bg": "#44475A",
        "tab_bg": "#191A21", "tab_fg": "#BFBFC2",
        "tab_selected_bg": "#282A36", "tab_selected_fg": "#F8F8F2",
        "dock_title_bg": "#191A21", "border": "#191A21",
        "terminal_bg": "#191A21", "terminal_fg": "#F8F8F2",
        "terminal_input_fg": "#50FA7B",
        "button_bg": "#44475A", "button_hover_bg": "#565970",
        "statusbar_bg": "#191A21", "statusbar_fg": "#BFBFC2",
        "error_color": "#FF5555", "warning_color": "#F1FA8C",
        "syntax": {
            "keyword": ("#FF79C6", True),
            "keyword_constant": ("#BD93F9", False),
            "builtin": ("#8BE9FD", False),
            "function": ("#50FA7B", False),
            "class": ("#50FA7B", True),
            "string": ("#F1FA8C", False),
            "number": ("#BD93F9", False),
            "operator": ("#FF79C6", False),
            "comment": ("#6272A4", False),
            "punctuation": ("#F8F8F2", False),
            "text": ("#F8F8F2", False),
        },
    },
    "nord": {
        "label": "Nord",
        "editor_bg": "#2E3440", "editor_fg": "#D8DEE9",
        "line_number_bg": "#272C36", "line_number_fg": "#4C566A",
        "current_line_bg": "#3B4252", "selection_bg": "#434C5E",
        "sidebar_bg": "#272C36", "sidebar_fg": "#D8DEE9",
        "sidebar_selected_bg": "#434C5E",
        "tab_bg": "#272C36", "tab_fg": "#9AA4B8",
        "tab_selected_bg": "#2E3440", "tab_selected_fg": "#ECEFF4",
        "dock_title_bg": "#272C36", "border": "#1E222A",
        "terminal_bg": "#272C36", "terminal_fg": "#D8DEE9",
        "terminal_input_fg": "#A3BE8C",
        "button_bg": "#3B4252", "button_hover_bg": "#434C5E",
        "statusbar_bg": "#272C36", "statusbar_fg": "#9AA4B8",
        "error_color": "#BF616A", "warning_color": "#EBCB8B",
        "syntax": {
            "keyword": ("#81A1C1", True),
            "keyword_constant": ("#B48EAD", False),
            "builtin": ("#8FBCBB", False),
            "function": ("#88C0D0", False),
            "class": ("#8FBCBB", True),
            "string": ("#A3BE8C", False),
            "number": ("#B48EAD", False),
            "operator": ("#81A1C1", False),
            "comment": ("#4C566A", False),
            "punctuation": ("#D8DEE9", False),
            "text": ("#D8DEE9", False),
        },
    },
    "one_dark": {
        "label": "One Dark",
        "editor_bg": "#282C34", "editor_fg": "#ABB2BF",
        "line_number_bg": "#21252B", "line_number_fg": "#5C6370",
        "current_line_bg": "#2C313C", "selection_bg": "#3E4451",
        "sidebar_bg": "#21252B", "sidebar_fg": "#ABB2BF",
        "sidebar_selected_bg": "#3E4451",
        "tab_bg": "#21252B", "tab_fg": "#767C86",
        "tab_selected_bg": "#282C34", "tab_selected_fg": "#D7DAE0",
        "dock_title_bg": "#21252B", "border": "#181A1F",
        "terminal_bg": "#21252B", "terminal_fg": "#ABB2BF",
        "terminal_input_fg": "#98C379",
        "button_bg": "#3E4451", "button_hover_bg": "#4B5263",
        "statusbar_bg": "#21252B", "statusbar_fg": "#767C86",
        "error_color": "#E06C75", "warning_color": "#E5C07B",
        "syntax": {
            "keyword": ("#C678DD", True),
            "keyword_constant": ("#D19A66", False),
            "builtin": ("#56B6C2", False),
            "function": ("#61AFEF", False),
            "class": ("#E5C07B", True),
            "string": ("#98C379", False),
            "number": ("#D19A66", False),
            "operator": ("#56B6C2", False),
            "comment": ("#5C6370", False),
            "punctuation": ("#ABB2BF", False),
            "text": ("#ABB2BF", False),
        },
    },
    "solarized_light": {
        "label": "Solarized Light",
        "editor_bg": "#FDF6E3", "editor_fg": "#657B83",
        "line_number_bg": "#EEE8D5", "line_number_fg": "#93A1A1",
        "current_line_bg": "#EEE8D5", "selection_bg": "#D6CFBA",
        "sidebar_bg": "#EEE8D5", "sidebar_fg": "#586E75",
        "sidebar_selected_bg": "#D6CFBA",
        "tab_bg": "#EEE8D5", "tab_fg": "#839496",
        "tab_selected_bg": "#FDF6E3", "tab_selected_fg": "#586E75",
        "dock_title_bg": "#EEE8D5", "border": "#D3CBB7",
        "terminal_bg": "#FDF6E3", "terminal_fg": "#657B83",
        "terminal_input_fg": "#859900",
        "button_bg": "#EEE8D5", "button_hover_bg": "#E4DCC5",
        "statusbar_bg": "#EEE8D5", "statusbar_fg": "#586E75",
        "error_color": "#DC322F", "warning_color": "#B58900",
        "syntax": {
            "keyword": ("#859900", True),
            "keyword_constant": ("#CB4B16", False),
            "builtin": ("#268BD2", False),
            "function": ("#268BD2", False),
            "class": ("#B58900", True),
            "string": ("#2AA198", False),
            "number": ("#D33682", False),
            "operator": ("#657B83", False),
            "comment": ("#93A1A1", False),
            "punctuation": ("#657B83", False),
            "text": ("#657B83", False),
        },
    },
    "gruvbox_dark": {
        "label": "Gruvbox Dark",
        "editor_bg": "#282828", "editor_fg": "#EBDBB2",
        "line_number_bg": "#1D2021", "line_number_fg": "#7C6F64",
        "current_line_bg": "#3C3836", "selection_bg": "#504945",
        "sidebar_bg": "#1D2021", "sidebar_fg": "#EBDBB2",
        "sidebar_selected_bg": "#504945",
        "tab_bg": "#1D2021", "tab_fg": "#A89984",
        "tab_selected_bg": "#282828", "tab_selected_fg": "#FBF1C7",
        "dock_title_bg": "#1D2021", "border": "#141617",
        "terminal_bg": "#1D2021", "terminal_fg": "#EBDBB2",
        "terminal_input_fg": "#B8BB26",
        "button_bg": "#3C3836", "button_hover_bg": "#504945",
        "statusbar_bg": "#1D2021", "statusbar_fg": "#A89984",
        "error_color": "#FB4934", "warning_color": "#FABD2F",
        "syntax": {
            "keyword": ("#FB4934", True),
            "keyword_constant": ("#D3869B", False),
            "builtin": ("#8EC07C", False),
            "function": ("#B8BB26", False),
            "class": ("#FABD2F", True),
            "string": ("#B8BB26", False),
            "number": ("#D3869B", False),
            "operator": ("#FE8019", False),
            "comment": ("#928374", False),
            "punctuation": ("#EBDBB2", False),
            "text": ("#EBDBB2", False),
        },
    },
}

DEFAULT_THEME = "dark"
DEFAULT_FONT_FAMILY = "Monospace"
DEFAULT_FONT_SIZE = 11


def get_theme(name: str) -> dict:
    return THEMES.get(name, THEMES[DEFAULT_THEME])


def theme_names():
    """[(clave, etiqueta), ...] en un orden estable para los combos."""
    order = (
        "dark", "light", "high_contrast",
        "dracula", "nord", "one_dark", "solarized_light", "gruvbox_dark",
    )
    return [(key, THEMES[key]["label"]) for key in order]


def available_monospace_fonts():
    """Fuentes monoespaciadas instaladas en el sistema, con las que tienen
    ligaduras conocidas primero (si están instaladas)."""
    db = QFontDatabase()
    all_families = set(db.families())
    fixed = [f for f in all_families if db.isFixedPitch(f)]

    preferred = [f for f in LIGATURE_FONTS if f in all_families]
    rest = sorted(f for f in fixed if f not in preferred)
    return preferred + rest


def _migrate_old_settings(settings):
    """Copia (una sola vez) lo que hubiera guardado con el nombre
    anterior del programa ("CodEditor"), para que renombrarlo a Tyrannus
    no resetee silenciosamente el tema, la sesión o las claves de IA ya
    configuradas por el usuario."""
    if settings.value(_MIGRATED_KEY, False, type=bool):
        return
    old = QSettings(_OLD_ORG_NAME, _OLD_APP_NAME)
    for key in old.allKeys():
        if not settings.contains(key):
            settings.setValue(key, old.value(key))
    settings.setValue(_MIGRATED_KEY, True)


def _settings():
    settings = QSettings(ORG_NAME, APP_NAME)
    _migrate_old_settings(settings)
    return settings


def load_theme_name() -> str:
    return _settings().value("theme", DEFAULT_THEME)


def save_theme_name(name: str):
    _settings().setValue("theme", name)


def load_font_family() -> str:
    return _settings().value("font_family", DEFAULT_FONT_FAMILY)


def save_font_family(family: str):
    _settings().setValue("font_family", family)


def _screen_density_scale() -> float:
    """Factor de escala de la pantalla principal (1.0 = densidad normal,
    ~96 DPI) según su densidad FÍSICA real (physicalDotsPerInch) — a
    diferencia del escalado lógico de Qt, esto NO depende de que el
    entorno de escritorio le haya avisado a Qt de ningún escalado (algo
    que en Linux el usuario tiene que configurar a mano, y muchas veces
    no lo hace). Devuelve 1.0 si no se puede determinar o si la pantalla
    ya es de densidad normal."""
    try:
        from PyQt5.QtWidgets import QApplication
        screen = QApplication.primaryScreen()
        if screen is None:
            return 1.0
        dpi = screen.physicalDotsPerInch()
        if not dpi or dpi <= 0:
            return 1.0
        scale = dpi / 96.0
        return scale if scale > 1.15 else 1.0
    except Exception:
        return 1.0


def _auto_default_font_size() -> int:
    """Si la pantalla real tiene densidad de píxeles alta sin que el
    entorno de escritorio avisara a Qt de ningún escalado, un tamaño
    "normal" en puntos (DEFAULT_FONT_SIZE) sale diminuto, porque esos
    puntos se traducen a muchos menos píxeles de los que el ojo espera
    en esa pantalla. Para que una instalación nueva ya arranque con un
    tamaño razonable — sin que el usuario tenga que descubrir Ctrl++ a
    tientas, como le pasó a quien reportó este bug — se escala el
    tamaño por defecto según _screen_density_scale, con un techo para no
    pasarse en pantallas realmente 4K/5K donde el usuario sí prefiere
    elegir su propio tamaño con Ctrl++."""
    scale = _screen_density_scale()
    if scale <= 1.0:
        return DEFAULT_FONT_SIZE
    size = round(DEFAULT_FONT_SIZE * scale)
    return max(DEFAULT_FONT_SIZE, min(size, 22))


def auto_cursor_width() -> int:
    """Ancho (en píxeles) del cursor de texto parpadeante. Qt dibuja por
    defecto un cursor de 1px — en la MISMA pantalla densa sin escalado
    de sistema operativo que hace falta compensar en _auto_default_font_size
    (ver ahí), 1px real es prácticamente imperceptible a simple vista, lo
    que se reportó como "no se ve la rallita que sale cuando uno
    escribe". Se escala con la misma densidad física de la pantalla, así
    que en una pantalla normal esto sigue devolviendo 1 (el valor por
    defecto de Qt, sin cambios)."""
    scale = _screen_density_scale()
    return max(1, min(round(scale), 4))


def load_font_size() -> int:
    settings = _settings()
    if not settings.contains("font_size"):
        # Todavía nadie tocó Ctrl++/Ctrl+- ni la Configuración en esta
        # máquina — se calcula un tamaño inicial acorde a la pantalla
        # real, en vez de asumir ciegamente DEFAULT_FONT_SIZE.
        return _auto_default_font_size()
    try:
        return int(settings.value("font_size", DEFAULT_FONT_SIZE))
    except (TypeError, ValueError):
        return DEFAULT_FONT_SIZE


def save_font_size(size: int):
    _settings().setValue("font_size", size)


def build_app_stylesheet(theme: dict) -> str:
    """Hoja de estilos para la ventana principal (sidebar, pestañas, docks,
    botones, barra de estado), parametrizada por tema."""
    return f"""
QMainWindow, QWidget {{ background-color: {theme['editor_bg']}; color: {theme['editor_fg']}; }}
QTreeView {{ background-color: {theme['sidebar_bg']}; color: {theme['sidebar_fg']}; border: none; }}
QTreeView::item:selected {{ background-color: {theme['sidebar_selected_bg']}; }}
QTabWidget::pane {{ border: none; top: 0px; }}
QTabBar::tab {{
    background: {theme['tab_bg']}; color: {theme['tab_fg']}; padding: 6px 14px; border: none;
}}
QTabBar::tab:selected {{ background: {theme['tab_selected_bg']}; color: {theme['tab_selected_fg']}; }}
QDockWidget::title {{ background: {theme['dock_title_bg']}; padding: 4px; }}
QMainWindow::separator {{
    background-color: {theme['border']};
    width: 4px; height: 4px;
}}
QMainWindow::separator:hover {{ background-color: {theme['selection_bg']}; }}
QSplitter::handle {{ background-color: {theme['border']}; }}
QSplitter::handle:horizontal {{ width: 4px; }}
QSplitter::handle:vertical {{ height: 4px; }}
QSplitter::handle:hover {{ background-color: {theme['selection_bg']}; }}
QLineEdit {{ background-color: {theme['terminal_bg']}; color: {theme['editor_fg']}; border: 1px solid {theme['selection_bg']}; padding: 4px; }}
QPushButton {{
    background-color: {theme['button_bg']}; color: {theme['editor_fg']}; border: none; padding: 5px 10px;
}}
QPushButton:hover {{ background-color: {theme['button_hover_bg']}; }}
QMenuBar {{ background-color: {theme['sidebar_bg']}; color: {theme['editor_fg']}; }}
QMenuBar::item:selected {{ background-color: {theme['selection_bg']}; }}
QMenu {{ background-color: {theme['sidebar_bg']}; color: {theme['editor_fg']}; }}
QMenu::item:selected {{ background-color: {theme['selection_bg']}; }}
QStatusBar {{ background-color: {theme['statusbar_bg']}; color: {theme['statusbar_fg']}; }}
QTableWidget {{ background-color: {theme['editor_bg']}; color: {theme['editor_fg']}; gridline-color: {theme['border']}; }}
QHeaderView::section {{ background-color: {theme['dock_title_bg']}; color: {theme['editor_fg']}; border: none; padding: 4px; }}
"""
