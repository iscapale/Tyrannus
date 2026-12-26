"""Panel 'Mapa del proyecto': un lienzo con zoom y paneo libres donde cada
archivo Python del proyecto aparece como una tarjeta que puedes arrastrar,
conectada por líneas a los archivos que importa. Al alejar el zoom ves la
arquitectura completa del proyecto de un vistazo; doble clic en una
tarjeta la abre en una pestaña normal del editor, para trabajar en ella
con total precisión. Al seleccionar una tarjeta (clic sencillo), se
iluminan ella y todos los archivos conectados directamente a ella (las
líneas que los unen también), y el resto del mapa se atenúa — útil para
ubicar de un vistazo quién depende de quién en un proyecto con muchos
archivos.

El mapa se organiza de forma JERÁRQUICA: los archivos que de verdad se
importan entre sí se agrupan y se ordenan en columnas según su nivel de
dependencia (ver project_dependency_graph.py); los que no se conectan
con ningún otro archivo del proyecto se dibujan aparte, más abajo, con
una tarjeta de borde punteado y una línea + etiqueta que separa
claramente esa zona de "sin conexión detectada" del resto del mapa.

Nada de esto mueve, renombra ni modifica archivos reales — solo decide
en qué posición del lienzo se dibuja cada tarjeta.

Las líneas se calculan analizando los imports de cada archivo (ver
project_dependency_graph.py) — una aproximación estática, no un grafo de
llamadas real, pero útil para orientarse en un proyecto con muchos
archivos."""
import os

from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QGraphicsView, QGraphicsScene, QGraphicsItem, QGraphicsRectItem,
    QGraphicsTextItem, QGraphicsLineItem,
)
from PyQt5.QtGui import QColor, QPen, QBrush, QFont, QPainter
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QLineF

from . import project_dependency_graph as graph


class _ProjectMapWorker(QThread):
    """Arma el grafo de dependencias en un hilo aparte, para no congelar
    la interfaz — build_graph() analiza con AST TODOS los archivos .py
    del proyecto (puede tardar varios cientos de ms en un proyecto de
    tamaño real), y antes se corría directo en regenerate(), en el hilo
    principal: eso es lo que hacía que guardar un archivo, o correrlo
    con F5 (que primero guarda si hay cambios sin guardar), se sintiera
    como que la app "se congela" un instante cada vez — justamente
    cuando el Mapa del proyecto ya se había mirado una vez (ver
    MainWindow._maybe_refresh_project_map), que es cuando se dispara
    solo en cada guardado.

    Esta clase solo hace el análisis de datos puro (build_graph,
    classify_connectivity, layout_nodes) — ninguna de esas funciones
    toca nada de Qt, así que es seguro correrlas fuera del hilo
    principal. Construir las tarjetas (QGraphicsItem) con el resultado
    sigue haciéndose en el hilo principal, en
    ProjectMapPanel._apply_regenerated_data, como debe ser (Qt no
    permite tocar objetos gráficos desde otro hilo)."""

    resultsReady = pyqtSignal(list, list, list, list, dict, object)
    # nodes, edges, groups, isolated_paths, positions, separator_y

    def __init__(self, project_root, parent=None):
        super().__init__(parent)
        self._project_root = project_root

    def run(self):
        nodes, edges = graph.build_graph(self._project_root)
        if not nodes:
            self.resultsReady.emit([], [], [], [], {}, None)
            return
        groups, isolated_paths = graph.classify_connectivity(nodes, edges)
        positions, separator_y = graph.layout_nodes(nodes, edges)
        self.resultsReady.emit(nodes, edges, groups, isolated_paths, positions, separator_y)

_NODE_W, _NODE_H = 170, 70

# Colores para los tres estados de resaltado al seleccionar una tarjeta
# (ver ProjectMapPanel._on_selection_changed). "normal"/"isolated" son los
# estados de siempre (sin ninguna tarjeta seleccionada); el resto solo se
# usan mientras hay una selección activa.
_BRUSH_NORMAL = QColor("#3E3D32")
_PEN_NORMAL = QColor("#75715E")
_BRUSH_ISOLATED = QColor("#2E2D26")
_PEN_ISOLATED = QColor("#5B5A4C")
_BRUSH_HIGHLIGHT = QColor("#3F5248")
_PEN_SELECTED = QColor("#FD971F")   # la(s) tarjeta(s) que seleccionaste
_PEN_CONNECTED = QColor("#A6E22E")  # las que se conectan directamente a ella(s)
_DIM_OPACITY = 0.25


class _FileNode(QGraphicsRectItem):
    def __init__(self, path, rel_path, lines, panel, isolated=False):
        super().__init__(0, 0, _NODE_W, _NODE_H)
        self.path = path
        self._panel = panel
        self.isolated = isolated
        self.setFlag(QGraphicsItem.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.ItemSendsGeometryChanges, True)
        self.setCursor(Qt.OpenHandCursor)
        tip = f"{rel_path}\nDoble clic para abrir · clic para ver sus conexiones"
        if isolated:
            tip += "\n(sin conexión detectada con otros archivos del proyecto)"
        self.setToolTip(tip)

        self._title = QGraphicsTextItem(os.path.basename(rel_path), self)
        bold_font = QFont()
        bold_font.setBold(True)
        self._title.setFont(bold_font)
        self._title.setPos(8, 6)
        self._title.setTextWidth(_NODE_W - 16)

        folder = os.path.dirname(rel_path) or "."
        self._subtitle = QGraphicsTextItem(f"{folder}\n{lines} líneas", self)
        small_font = QFont()
        small_font.setPointSize(max(small_font.pointSize() - 2, 7))
        self._subtitle.setFont(small_font)
        self._subtitle.setPos(8, 28)
        self._subtitle.setTextWidth(_NODE_W - 16)

        self.set_highlight_state("normal")

    def set_highlight_state(self, state):
        """Cambia el estilo de la tarjeta según el resaltado por selección:
        "normal" (nada seleccionado, estilo de siempre), "selected" (esta
        tarjeta es la que seleccionaste), "connected" (se conecta
        directamente con la que seleccionaste) o "dimmed" (no tiene
        relación con la selección actual, se atenúa para que resalten
        las demás)."""
        self.setOpacity(_DIM_OPACITY if state == "dimmed" else 1.0)

        if state == "selected":
            self.setBrush(QBrush(_BRUSH_HIGHLIGHT))
            self.setPen(QPen(_PEN_SELECTED, 2.4))
            title_color, subtitle_color = QColor("#F8F8F2"), QColor("#D6D6D6")
        elif state == "connected":
            self.setBrush(QBrush(_BRUSH_HIGHLIGHT))
            self.setPen(QPen(_PEN_CONNECTED, 2.0))
            title_color, subtitle_color = QColor("#F8F8F2"), QColor("#D6D6D6")
        elif self.isolated:
            self.setBrush(QBrush(_BRUSH_ISOLATED))
            self.setPen(QPen(_PEN_ISOLATED, 1, Qt.DashLine))
            title_color, subtitle_color = QColor("#B0B0A8"), QColor("#7A7A70")
        else:
            self.setBrush(QBrush(_BRUSH_NORMAL))
            self.setPen(QPen(_PEN_NORMAL, 1))
            title_color, subtitle_color = QColor("#F8F8F2"), QColor("#A6A6A6")

        self._title.setDefaultTextColor(title_color)
        self._subtitle.setDefaultTextColor(subtitle_color)

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged:
            self._panel._update_edges_for(self)
        return super().itemChange(change, value)

    def mouseDoubleClickEvent(self, event):
        self._panel.fileActivated.emit(self.path)
        super().mouseDoubleClickEvent(event)

    def center(self):
        return self.scenePos() + self.rect().center()


class _ProjectMapView(QGraphicsView):
    def __init__(self, scene, parent=None):
        super().__init__(scene, parent)
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)

    def wheelEvent(self, event):
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.scale(factor, factor)


class ProjectMapPanel(QWidget):
    # Se emite con la ruta completa del archivo, al hacer doble clic en su
    # tarjeta (MainWindow lo conecta para abrirlo en una pestaña normal).
    fileActivated = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._project_root = None
        self._nodes_by_path = {}
        self._edge_items = []  # [(line_item, nodo_origen, nodo_destino), ...]
        self._adjacency = {}   # ruta -> {rutas conectadas directamente}, en ambos sentidos

        # --- Análisis en segundo plano (ver _ProjectMapWorker más arriba
        # y regenerate()/_apply_regenerated_data más abajo) --------------
        self._regen_worker = None
        # Si regenerate() se pide de nuevo mientras YA hay un análisis
        # corriendo (p. ej. dos guardados seguidos), no se lanza un
        # segundo hilo encima — se recuerda acá el preserve_view pedido
        # y, apenas termina el que está corriendo, se vuelve a lanzar
        # una vez más solo (ver _on_regen_worker_finished).
        self._regen_pending_preserve_view = None
        self._saved_transform = None
        self._saved_center = None

        self._edge_pen_normal = QPen(QColor("#66D9EF"))
        self._edge_pen_normal.setWidthF(1.4)
        self._edge_pen_highlight = QPen(QColor("#A6E22E"))
        self._edge_pen_highlight.setWidthF(2.6)

        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        self.info_label = QLabel("Abre una carpeta de proyecto para ver su mapa.")
        self.info_label.setWordWrap(True)
        toolbar.addWidget(self.info_label, stretch=1)
        self.regenerate_button = QPushButton("⟳ Regenerar mapa")
        self.regenerate_button.setToolTip(
            "Vuelve a analizar los imports del proyecto y redibuja el mapa "
            "(útil después de crear/borrar archivos o cambiar imports). "
            "También se regenera solo cada vez que guardas un archivo .py "
            "del proyecto, conservando el zoom/paneo actual."
        )
        self.regenerate_button.clicked.connect(self.regenerate)
        toolbar.addWidget(self.regenerate_button)
        self.fit_button = QPushButton("Encuadrar todo")
        self.fit_button.clicked.connect(self._fit_all)
        toolbar.addWidget(self.fit_button)
        layout.addLayout(toolbar)

        self.scene = QGraphicsScene(self)
        self.scene.selectionChanged.connect(self._on_selection_changed)
        self.view = _ProjectMapView(self.scene, self)
        layout.addWidget(self.view)

    def set_project_root(self, root_dir):
        self._project_root = root_dir

    def regenerate(self, preserve_view=False):
        """Reconstruye el mapa analizando de nuevo los imports del
        proyecto. Con `preserve_view=True` (usado por MainWindow al
        guardar un archivo, ver _maybe_refresh_project_map) conserva el
        zoom y el paneo actuales del lienzo en vez de reencuadrar todo —
        así la regeneración automática no te saca del punto del mapa que
        estabas mirando. El botón "⟳ Regenerar mapa" (clic manual) sigue
        reencuadrando siempre, como antes.

        El análisis de imports (build_graph, lo lento: recorre con AST
        TODOS los .py del proyecto) corre en un hilo aparte
        (_ProjectMapWorker) — antes se hacía acá mismo, en el hilo
        principal, y como esto se dispara solo cada vez que guardás un
        archivo .py (una vez que esta pestaña ya se miró una vez), la
        app se sentía "congelada" un instante en CADA guardado o F5."""
        if not self._project_root or not os.path.isdir(self._project_root):
            self.info_label.setText("Abre una carpeta de proyecto para ver su mapa.")
            return

        if self._regen_worker is not None and self._regen_worker.isRunning():
            self._regen_pending_preserve_view = preserve_view
            return

        had_items = bool(self.scene.items())
        self._saved_transform = self.view.transform() if (preserve_view and had_items) else None
        self._saved_center = (
            self.view.mapToScene(self.view.viewport().rect().center())
            if self._saved_transform is not None else None
        )
        # El mapa VIEJO se queda en pantalla tal cual hasta que el nuevo
        # esté listo (ver _apply_regenerated_data) — nada se borra acá,
        # así no hay un parpadeo a "mapa vacío" mientras se analiza.
        self.regenerate_button.setEnabled(False)
        self.info_label.setText("Analizando el proyecto…")

        self._regen_worker = _ProjectMapWorker(self._project_root, self)
        self._regen_worker.resultsReady.connect(self._apply_regenerated_data)
        self._regen_worker.finished.connect(self._on_regen_worker_finished)
        self._regen_worker.start()

    def _on_regen_worker_finished(self):
        self.regenerate_button.setEnabled(True)
        worker = self._regen_worker
        self._regen_worker = None
        if worker is not None:
            worker.deleteLater()
        if self._regen_pending_preserve_view is not None:
            preserve_view = self._regen_pending_preserve_view
            self._regen_pending_preserve_view = None
            self.regenerate(preserve_view=preserve_view)

    def _apply_regenerated_data(self, nodes, edges, groups, isolated_paths, positions, separator_y):
        """Recibe el resultado del análisis en segundo plano
        (_ProjectMapWorker.resultsReady) y arma la escena — esta parte sí
        tiene que correr en el hilo principal (Qt no permite tocar
        QGraphicsItem desde otro hilo), pero es la parte rápida."""
        # Se vacían ANTES de scene.clear(): si borrar la escena dispara
        # selectionChanged (lo hace), el manejador no debe tocar tarjetas
        # o líneas que Qt ya está destruyendo del lado C++.
        self._nodes_by_path = {}
        self._edge_items = []
        self._adjacency = {}
        self.scene.clear()

        if not nodes:
            self.info_label.setText("No se encontraron archivos .py en este proyecto.")
            return

        isolated_set = set(isolated_paths)

        for node in nodes:
            path = node["path"]
            item = _FileNode(
                path, node["rel_path"], node["lines"], self,
                isolated=path in isolated_set,
            )
            x, y = positions.get(path, (0, 0))
            item.setPos(x - _NODE_W / 2, y - _NODE_H / 2)
            self.scene.addItem(item)
            self._nodes_by_path[path] = item

        for a, b in edges:
            node_a = self._nodes_by_path.get(a)
            node_b = self._nodes_by_path.get(b)
            if node_a is None or node_b is None:
                continue
            line = QGraphicsLineItem(QLineF(node_a.center(), node_b.center()))
            line.setPen(self._edge_pen_normal)
            line.setZValue(-1)
            self.scene.addItem(line)
            self._edge_items.append((line, node_a, node_b))
            self._adjacency.setdefault(a, set()).add(b)
            self._adjacency.setdefault(b, set()).add(a)

        if separator_y is not None and positions:
            xs = [x for (x, _y) in positions.values()]
            left = min(xs) - _NODE_W
            right = max(xs) + _NODE_W
            divider_pen = QPen(QColor("#75715E"), 1, Qt.DashLine)
            divider = QGraphicsLineItem(QLineF(left, separator_y, right, separator_y))
            divider.setPen(divider_pen)
            divider.setZValue(-2)
            self.scene.addItem(divider)

            label = QGraphicsTextItem(
                "— Sin conexión detectada con otros archivos del proyecto —"
            )
            label.setDefaultTextColor(QColor("#A6A6A6"))
            italic_font = QFont()
            italic_font.setItalic(True)
            label.setFont(italic_font)
            label.setPos(left, separator_y + 6)
            label.setZValue(-2)
            self.scene.addItem(label)

        self.info_label.setText(
            f"{len(nodes)} archivo(s): {len(groups)} grupo(s) conectado(s) por sus imports "
            f"y {len(isolated_paths)} sin conexión detectada — doble clic en una tarjeta "
            "para abrirla."
        )
        if self._saved_transform is not None:
            self.view.setTransform(self._saved_transform)
            self.view.centerOn(self._saved_center)
        else:
            self._fit_all()
        self._saved_transform = None
        self._saved_center = None

    def _on_selection_changed(self):
        """Al seleccionar una o más tarjetas, resalta a ellas y a los
        archivos conectados directamente (por import, en cualquier
        sentido), y atenúa el resto — tanto tarjetas como líneas — para
        que las conexiones destaquen de un vistazo. Sin nada seleccionado,
        todo vuelve a su estilo normal."""
        selected_nodes = [item for item in self.scene.selectedItems()
                          if isinstance(item, _FileNode)]

        if not selected_nodes:
            for item in self._nodes_by_path.values():
                item.set_highlight_state("normal")
            for line, _a, _b in self._edge_items:
                line.setPen(self._edge_pen_normal)
                line.setOpacity(1.0)
            return

        selected_paths = {n.path for n in selected_nodes}
        connected_paths = set()
        for path in selected_paths:
            connected_paths |= self._adjacency.get(path, set())
        connected_paths -= selected_paths

        for path, item in self._nodes_by_path.items():
            if path in selected_paths:
                item.set_highlight_state("selected")
            elif path in connected_paths:
                item.set_highlight_state("connected")
            else:
                item.set_highlight_state("dimmed")

        for line, node_a, node_b in self._edge_items:
            touches_selection = node_a.path in selected_paths or node_b.path in selected_paths
            if touches_selection:
                line.setPen(self._edge_pen_highlight)
                line.setOpacity(1.0)
            else:
                line.setPen(self._edge_pen_normal)
                line.setOpacity(_DIM_OPACITY * 0.6)

    def _update_edges_for(self, moved_node):
        for line, node_a, node_b in self._edge_items:
            if node_a is moved_node or node_b is moved_node:
                line.setLine(QLineF(node_a.center(), node_b.center()))

    def _fit_all(self):
        if self.scene.items():
            rect = self.scene.itemsBoundingRect().adjusted(-40, -40, 40, 40)
            self.view.fitInView(rect, Qt.KeepAspectRatio)
