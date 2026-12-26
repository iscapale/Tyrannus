"""Analiza las dependencias (imports) entre los archivos .py de un
proyecto, para dibujarlas como un mapa visual (ver project_map_panel.py),
y calcula una disposición ("layout") JERÁRQUICA de nodos para dibujarlo
en un lienzo: los archivos que de verdad se importan entre sí quedan
agrupados y ordenados por niveles de dependencia, y los que no se
conectan con nadie se separan aparte, en su propia zona.

Este análisis es puramente de DIBUJO: no mueve, renombra ni toca ningún
archivo real del proyecto, solo decide en qué (x, y) dibujar su tarjeta
en el mapa.

Es un análisis ESTÁTICO y aproximado, basado en las declaraciones
`import`/`from ... import` de cada archivo (con `ast`, igual que
semantic_search.py) — no es un grafo de llamadas real, y no detecta
imports dinámicos (`importlib.import_module(...)`) ni condicionales
complejos. Aun así, para la enorme mayoría del código da un mapa bastante
fiel de "qué archivo depende de cuál"."""
import ast
import os

_IGNORED_DIRS = {"__pycache__", ".git", "node_modules", ".venv", "venv", ".idea", ".codeditor_history"}
_MAX_FILE_SIZE = 1_000_000
_MAX_FILES = 250


def _list_py_files(root_dir):
    files = []
    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames[:] = [d for d in dirnames if d not in _IGNORED_DIRS]
        for name in sorted(filenames):
            if name.endswith(".py"):
                files.append(os.path.join(dirpath, name))
                if len(files) >= _MAX_FILES:
                    return files
    return files


def _module_name_for(path, root_dir):
    """'carpeta/archivo.py' -> 'carpeta.archivo' (nombre de módulo relativo
    al proyecto, para compararlo contra lo que otros archivos importan)."""
    rel = os.path.relpath(path, root_dir)
    if rel.endswith(".py"):
        rel = rel[:-3]
    rel = rel.replace(os.sep, ".")
    if rel.endswith(".__init__"):
        rel = rel[: -len(".__init__")]
    return rel


def _imported_names(source, is_package_init, current_module_parts, project_modules):
    """Conjunto de nombres de módulo del PROYECTO que un archivo importa.

    Recibe `project_modules` (el diccionario módulo->ruta de todo el
    proyecto) para, en cada `from X import Y`, resolver el candidato más
    específico que de verdad exista como módulo del proyecto —
    'X.Y' (Y es un submódulo) si existe, si no 'X' (Y es un nombre dentro
    de X) si ese existe, y si ninguno existe no se agrega nada (seguramente
    sea una dependencia externa, o un nombre que no es un módulo real).
    Sin esto, un solo `from pkg import helper` generaría dos aristas
    (hacia 'pkg' y hacia 'pkg.helper') en vez de la correcta."""
    names = set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return names

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                up = node.level - (1 if is_package_init else 0)
                base_parts = current_module_parts[: len(current_module_parts) - up] \
                    if up > 0 else current_module_parts
                if node.module:
                    base = ".".join([*base_parts, node.module]) if base_parts else node.module
                else:
                    base = ".".join(base_parts)
            else:
                base = node.module or ""

            for alias in node.names:
                if alias.name == "*":
                    if base:
                        names.add(base)
                    continue
                specific = f"{base}.{alias.name}" if base else alias.name
                if specific in project_modules:
                    names.add(specific)
                elif base in project_modules:
                    names.add(base)
                # si ninguno coincide con un módulo del proyecto, no se
                # agrega nada: build_graph igual intenta un último
                # emparejamiento por prefijo más abajo, para imports
                # absolutos con ruta punteada ('import pkg.util').
    return names


def build_graph(root_dir):
    """Devuelve (nodos, aristas):
      nodos: lista de dicts {"path", "rel_path", "module", "lines"}.
      aristas: lista de (ruta_origen, ruta_destino) — origen importa destino.
    Ambos solo entre archivos DENTRO del proyecto (una dependencia externa
    como 'os' o 'PyQt5' no aparece como nodo ni como arista)."""
    if not root_dir or not os.path.isdir(root_dir):
        return [], []

    paths = _list_py_files(root_dir)
    modules = {}
    nodes = []
    sources = {}

    for path in paths:
        module = _module_name_for(path, root_dir)
        modules[module] = path
        try:
            if os.path.getsize(path) > _MAX_FILE_SIZE:
                source = ""
            else:
                with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                    source = fh.read()
        except Exception:
            source = ""
        sources[path] = source
        nodes.append({
            "path": path,
            "rel_path": os.path.relpath(path, root_dir),
            "module": module,
            "lines": source.count("\n") + 1 if source else 0,
        })

    edges = []
    for node in nodes:
        path = node["path"]
        module_parts = node["module"].split(".")
        is_init = os.path.basename(path) == "__init__.py"
        imported = _imported_names(sources.get(path, ""), is_init, module_parts, modules)
        for name in imported:
            target_path = modules.get(name)
            if target_path is None:
                for mod_name, mod_path in modules.items():
                    if name.startswith(mod_name + "."):
                        target_path = mod_path
                        break
            if target_path and target_path != path:
                edges.append((path, target_path))

    seen = set()
    unique_edges = []
    for e in edges:
        if e not in seen:
            seen.add(e)
            unique_edges.append(e)

    return nodes, unique_edges


def classify_connectivity(nodes, edges):
    """Separa los archivos del proyecto en dos grupos:

      grupos: lista de "islas" — listas de rutas de archivo que SÍ están
              conectadas entre sí (directa o indirectamente, en cualquier
              sentido de import), cada una con 2 o más archivos.
      aislados: lista de rutas de archivos que no importan a NINGÚN otro
                archivo del proyecto ni son importados por ninguno (ni
                siquiera a través de un tercero) — "sueltos" en el grafo.

    Se usa tanto para calcular el layout jerárquico como para que
    project_map_panel.py dibuje los aislados en su propio estilo/zona."""
    paths = [node["path"] for node in nodes]
    neighbors = {p: set() for p in paths}
    for a, b in edges:
        if a in neighbors and b in neighbors:
            neighbors[a].add(b)
            neighbors[b].add(a)

    isolated = [p for p in paths if not neighbors[p]]
    isolated_set = set(isolated)

    visited = set(isolated_set)
    groups = []
    for start in paths:
        if start in visited:
            continue
        # Recorrido en anchura para hallar toda la "isla" conectada a start.
        component = []
        queue = [start]
        visited.add(start)
        while queue:
            current = queue.pop()
            component.append(current)
            for neighbor in neighbors[current]:
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(neighbor)
        groups.append(component)

    return groups, isolated


def _layer_component(component_paths, edges):
    """Dentro de UNA isla conectada, asigna a cada archivo un "nivel"
    (0, 1, 2, ...) según qué tan lejos está de los archivos "raíz" —
    los que nadie dentro de la isla importa (probablemente los puntos de
    entrada: main_window.py, main.py, etc.). Así, al dibujar, los niveles
    se traducen en columnas de izquierda (raíces) a derecha (sus
    dependencias), como un diagrama de arquitectura.

    Es una aproximación: si hay un ciclo de imports que abarca toda la
    isla (nadie queda sin "padre"), se elige como raíz el archivo con
    menos imports entrantes dentro de la isla, para no dejar el cálculo
    sin punto de partida."""
    component_set = set(component_paths)
    incoming = {p: set() for p in component_paths}
    outgoing = {p: set() for p in component_paths}
    for a, b in edges:
        if a in component_set and b in component_set and a != b:
            outgoing[a].add(b)
            incoming[b].add(a)

    roots = [p for p in component_paths if not incoming[p]]
    if not roots:
        roots = [min(component_paths, key=lambda p: len(incoming[p]))]

    # BFS "primera asignación gana": el nivel de un archivo es la distancia
    # (siguiendo imports) más corta desde alguna raíz. A propósito NO se
    # vuelve a visitar un nodo ya asignado (así un ciclo de imports, por
    # ejemplo a.py <-> b.py, no provoca un bucle infinito de niveles
    # subiendo para siempre: cada archivo recibe un único nivel, el más
    # cercano a una raíz, y ahí se queda).
    level = {}
    queue = []
    for r in roots:
        level[r] = 0
        queue.append(r)
    while queue:
        current = queue.pop(0)
        for nxt in outgoing[current]:
            if nxt not in level:
                level[nxt] = level[current] + 1
                queue.append(nxt)

    # Por si quedó algo sin visitar (no debería pasar, ya que la isla es
    # por conexión no dirigida y partimos de sus raíces, pero por
    # seguridad ante casos raros de ciclos):
    for p in component_paths:
        if p not in level:
            level[p] = 0

    return level


_COL_W = 260
_ROW_H = 110
_GROUP_MARGIN_X = 90
_GROUP_MARGIN_Y = 80
_MAX_ROW_WIDTH = 2600
_ISOLATED_COLS_W = 230
_ISOLATED_ROW_H = 100


def layout_nodes(nodes, edges, width=1800, height=1200, iterations=100):
    """Disposición JERÁRQUICA del mapa del proyecto:

      1. Agrupa los archivos en "islas" según sus conexiones de import
         (classify_connectivity) — nada se agrupa por carpeta ni por
         nombre, solo por si de verdad se importan entre sí.
      2. Cada isla se dibuja en capas: los archivos "raíz" (que nadie
         importa dentro de la isla) a la izquierda, y sus dependencias
         hacia la derecha, nivel por nivel — como un diagrama de
         arquitectura, no una nube de puntos.
      3. Las islas se acomodan una junto a otra (la más grande primero),
         en filas, dejando separación clara entre cada una.
      4. Los archivos que no se conectan con NINGÚN otro (ni los importan
         ni importan a nadie) se colocan todos juntos, aparte, debajo de
         las islas — señalados con una línea y una etiqueta por
         project_map_panel.py.

    Devuelve (posiciones, y_separador):
      posiciones: dict ruta -> (x, y) — el centro de cada tarjeta.
      y_separador: coordenada Y donde empieza la zona de "sin conexión",
                   o None si no hay ningún archivo aislado."""
    if not nodes:
        return {}, None

    groups, isolated = classify_connectivity(nodes, edges)
    groups.sort(key=len, reverse=True)

    pos = {}
    cursor_x, cursor_y = _GROUP_MARGIN_X, _GROUP_MARGIN_Y
    row_height = 0.0
    max_x_used = 0.0

    for component in groups:
        level = _layer_component(component, edges)
        by_level = {}
        for p in component:
            by_level.setdefault(level[p], []).append(p)
        for lvl in by_level:
            by_level[lvl].sort()  # orden estable y determinista

        max_level = max(by_level)
        max_count = max(len(v) for v in by_level.values())
        comp_width = (max_level + 1) * _COL_W
        comp_height = max_count * _ROW_H

        if cursor_x > _GROUP_MARGIN_X and cursor_x + comp_width > _MAX_ROW_WIDTH:
            cursor_x = _GROUP_MARGIN_X
            cursor_y += row_height + _GROUP_MARGIN_Y
            row_height = 0.0

        for lvl, members in by_level.items():
            col_x = cursor_x + lvl * _COL_W + _COL_W / 2
            top_y = cursor_y + (comp_height - len(members) * _ROW_H) / 2
            for i, p in enumerate(members):
                pos[p] = (col_x, top_y + i * _ROW_H + _ROW_H / 2)

        cursor_x += comp_width + _GROUP_MARGIN_X
        row_height = max(row_height, comp_height)
        max_x_used = max(max_x_used, cursor_x)

    connected_bottom = cursor_y + row_height if groups else _GROUP_MARGIN_Y
    separator_y = None

    if isolated:
        separator_y = connected_bottom + _GROUP_MARGIN_Y / 2
        isolated_top = separator_y + _GROUP_MARGIN_Y
        isolated_sorted = sorted(isolated)
        cols = max(1, min(len(isolated_sorted), _MAX_ROW_WIDTH // _ISOLATED_COLS_W))
        for i, p in enumerate(isolated_sorted):
            row, col = divmod(i, cols)
            pos[p] = (
                _GROUP_MARGIN_X + col * _ISOLATED_COLS_W + _ISOLATED_COLS_W / 2,
                isolated_top + row * _ISOLATED_ROW_H + _ISOLATED_ROW_H / 2,
            )

    return pos, separator_y
