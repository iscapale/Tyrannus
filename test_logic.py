"""Pruebas de la lógica que NO depende de QApplication/Qt GUI:
completer.py, nl2bash.py, keywords.py, y el tokenizado de highlighter.py
(Pygments puro, sin QSyntaxHighlighter)."""
import sys
import os
import traceback

sys.path.insert(0, os.path.dirname(__file__))

failures = []


def check(label, condition):
    status = "OK" if condition else "FALLO"
    print(f"[{status}] {label}")
    if not condition:
        failures.append(label)


def main():
    from codeditor import keywords, completer, nl2bash, fuzzy, snippets, linter, flowchart, history, theme_manager
    from codeditor import doc_generator, free_llm
    from codeditor import run_commands, formatter, flowchart_generic
    from codeditor import ai_copilot, ai_settings
    import shutil as _shutil
    import ast
    import json
    import urllib.request
    import urllib.error
    from unittest import mock
    from pygments import lex
    from pygments.lexers import get_lexer_for_filename

    # --- snippets.py (tab-stops) ---
    plain, stops = snippets.parse_snippet("for ${1:item} in ${2:iterable}:\n    ${0:pass}")
    check(f"parse_snippet produce el texto plano esperado (obtuvo {plain!r})",
          plain == "for item in iterable:\n    pass")
    check(f"parse_snippet encuentra 3 tabstops en orden 1,2,0 (obtuvo {[t['index'] for t in stops]})",
          [t["index"] for t in stops] == [1, 2, 0])
    check("el primer tabstop ('item') tiene el offset correcto",
          plain[stops[0]["start"]:stops[0]["start"] + stops[0]["length"]] == "item")
    check("el segundo tabstop ('iterable') tiene el offset correcto",
          plain[stops[1]["start"]:stops[1]["start"] + stops[1]["length"]] == "iterable")
    check("el tabstop $0 ('pass') tiene el offset correcto",
          plain[stops[2]["start"]:stops[2]["start"] + stops[2]["length"]] == "pass")

    indented_text, indented_stops = snippets.apply_indent(plain, stops, "    ")
    check(f"apply_indent reindenta la segunda línea (obtuvo {indented_text!r})",
          indented_text == "for item in iterable:\n        pass")
    check("apply_indent ajusta el offset del tabstop en la línea reindentada",
          indented_text[indented_stops[2]["start"]:indented_stops[2]["start"] + indented_stops[2]["length"]] == "pass")

    check("snippets_for_extension('.py') incluye el disparador 'for'",
          "for" in snippets.snippets_for_extension(".py"))
    check("snippets_for_extension('.xyz') devuelve vacío para extensión desconocida",
          snippets.snippets_for_extension(".xyz") == {})

    # --- completer.signature_help (Jedi) ---
    code = "def saludar(nombre, saludo='Hola'):\n    pass\n\nsaludar("
    sig = completer.signature_help(code, "prueba.py", 4, len("saludar("))
    check(f"signature_help detecta la firma de saludar() (obtuvo {sig!r})",
          sig is not None and "saludar(" in sig and "nombre" in sig)

    # --- linter.py (pyflakes en segundo plano) ---
    check(f"linter.is_lintable('x.py') es True (pyflakes instalado: {linter.HAS_PYFLAKES})",
          linter.is_lintable("x.py") == linter.HAS_PYFLAKES)
    check("linter.is_lintable('x.js') es False (pyflakes es solo para Python)",
          linter.is_lintable("x.js") is False)
    if linter.HAS_PYFLAKES:
        import ast as _ast
        from pyflakes.checker import Checker as _Checker
        bad_code = "import os\nx = 1\n"  # 'os' importado pero no usado
        tree = _ast.parse(bad_code, filename="prueba.py")
        checker = _Checker(tree, filename="prueba.py")
        check(f"pyflakes detecta el import 'os' no usado (obtuvo {len(checker.messages)} mensaje(s))",
              len(checker.messages) >= 1)

    # --- flowchart.py (diagrama de flujo con Graphviz) ---
    check(f"flowchart.HAS_GRAPHVIZ es True en este entorno (obtuvo {flowchart.HAS_GRAPHVIZ})",
          flowchart.HAS_GRAPHVIZ)
    sample_code = (
        "def procesar(items):\n"
        "    total = 0\n"
        "    for item in items:\n"
        "        if item > 0:\n"
        "            total += item\n"
        "        else:\n"
        "            continue\n"
        "    return total\n"
    )
    check("list_functions encuentra 'procesar'",
          flowchart.list_functions(sample_code) == ["procesar"])
    if flowchart.HAS_GRAPHVIZ:
        dot = flowchart.build_flowchart(sample_code, "procesar")
        source = dot.source
        check("el diagrama incluye el nodo 'Inicio'", "Inicio" in source)
        check("el diagrama incluye el rombo de la condición 'item > 0'", "item > 0" in source)
        check("el diagrama incluye la arista 'Sí'", '"Sí"' in source or "Sí" in source)
        png_bytes = flowchart.render_png_bytes(dot)
        check(f"render_png_bytes produce un PNG válido (firma PNG, {len(png_bytes)} bytes)",
              png_bytes[:8] == b"\x89PNG\r\n\x1a\n")

        try:
            flowchart.build_flowchart("def f(:\n    pass", "f")
            check("build_flowchart lanza FlowchartError con sintaxis inválida", False)
        except flowchart.FlowchartError:
            check("build_flowchart lanza FlowchartError con sintaxis inválida", True)

        try:
            flowchart.build_flowchart(sample_code, "no_existe")
            check("build_flowchart lanza FlowchartError si la función no existe", False)
        except flowchart.FlowchartError:
            check("build_flowchart lanza FlowchartError si la función no existe", True)

        # function_name=None (lo que el panel envía al elegir "(módulo
        # completo)") debe graficar TODO el módulo, no solo la primera
        # función que encuentre — ese era justo el bug reportado: elegir
        # "(módulo completo)" terminaba mostrando el diagrama de la
        # primera función igual, con su nombre en el título.
        module_code = (
            "import os\n\n"
            "CONST = 1\n\n"
            + sample_code  # la función 'procesar' de arriba, como segunda función
            + "\ndef otra():\n    return CONST\n"
        )
        dot_module = flowchart.build_flowchart(module_code, None)
        module_source = dot_module.source
        check("build_flowchart(code, None) titula el diagrama 'módulo' (no una función)",
              'label="módulo"' in module_source)
        check("el diagrama de 'módulo completo' incluye el import de primer nivel",
              "import os" in module_source)
        check("el diagrama de 'módulo completo' incluye la constante de primer nivel",
              "CONST = 1" in module_source)
        check("el diagrama de 'módulo completo' incluye AMBAS funciones como cajas, "
              "no solo la primera",
              "def procesar" in module_source and "def otra" in module_source)
        check("el diagrama de 'módulo completo' NO se mete dentro del cuerpo de 'procesar' "
              "(el 'for' de esa función no debería aparecer aquí)",
              "for item in items" not in module_source)

    # --- history.py (snapshots de versiones) ---
    import tempfile as _tempfile
    import shutil as _shutil
    tmp_dir = _tempfile.mkdtemp(prefix="codeditor_history_test_")
    try:
        fake_file = os.path.join(tmp_dir, "ejemplo.py")
        with open(fake_file, "w") as fh:
            fh.write("version 0")
        check("list_snapshots empieza vacío", history.list_snapshots(fake_file) == [])
        history.save_snapshot(fake_file, "version 1 guardada")
        history.save_snapshot(fake_file, "version 2 guardada")
        snaps = history.list_snapshots(fake_file)
        check(f"list_snapshots devuelve 2 snapshots en orden (más reciente primero) (obtuvo {len(snaps)})",
              len(snaps) == 2)
        if snaps:
            content_mas_reciente = history.read_snapshot(snaps[0][1])
            check(f"el snapshot más reciente es 'version 2 guardada' (obtuvo {content_mas_reciente!r})",
                  content_mas_reciente == "version 2 guardada")
    finally:
        _shutil.rmtree(tmp_dir, ignore_errors=True)

    # --- fuzzy.py (paleta de comandos / ir a archivo) ---
    check("fuzzy_score 'mw' en 'main_window.py' coincide",
          fuzzy.fuzzy_score("mw", "main_window.py") is not None)
    check("fuzzy_score 'xyz' en 'main_window.py' NO coincide",
          fuzzy.fuzzy_score("xyz", "main_window.py") is None)
    check("fuzzy_score vacío siempre coincide con puntaje 0",
          fuzzy.fuzzy_score("", "cualquier_cosa.py") == 0)
    filtered = fuzzy.fuzzy_filter(
        "tw", ["main_window.py", "nl2bash.py", "terminal_widget.py"]
    )
    check(f"fuzzy_filter 'tw' encuentra terminal_widget.py (obtuvo {filtered})",
          filtered == ["terminal_widget.py"])
    exact_prefix_first = fuzzy.fuzzy_filter(
        "main", ["main_window.py", "terminal_widget.py", "mainframe.py"]
    )
    check(f"fuzzy_filter 'main' prioriza coincidencia compacta/temprana (obtuvo {exact_prefix_first})",
          exact_prefix_first[0] in ("main_window.py", "mainframe.py"))

    # --- keywords.py ---
    check("keywords python incluye 'def'", "def" in keywords.keywords_for_extension(".py"))
    check("keywords bash incluye 'grep'", "grep" in keywords.keywords_for_extension(".sh"))
    check("keywords rust incluye 'fn'", "fn" in keywords.keywords_for_extension(".rs"))
    check("extension desconocida cae a GENERIC",
          keywords.keywords_for_extension(".xyz") == keywords.GENERIC)

    # --- completer.py: word_completions (genérico) ---
    text = "function calcular_total(precio, cantidad) { return precio * cantidad; }"
    matches = completer.word_completions(text, "app.js", "calc")
    check("word_completions encuentra 'calcular_total'", "calcular_total" in matches)

    matches2 = completer.word_completions(text, "app.js", "ret")
    check("word_completions sugiere keyword 'return'", "return" in matches2)

    # --- completer.py: Jedi (Python real) ---
    check("Jedi está disponible", completer.HAS_JEDI)
    python_code = (
        "import os\n"
        "\n"
        "def saludar(nombre):\n"
        "    return 'hola ' + nombre\n"
        "\n"
        "salu"
    )
    line = python_code.count("\n") + 1
    column = len(python_code.splitlines()[-1])
    results = completer.get_completions(python_code, "prueba.py", line, column, "salu")
    check(f"Jedi sugiere 'saludar' tras escribir 'salu' (obtuvo: {results})",
          "saludar" in results)

    os_code = "import os\nos.ge"
    line2 = os_code.count("\n") + 1
    column2 = len(os_code.splitlines()[-1])
    results2 = completer.get_completions(os_code, "prueba2.py", line2, column2, "ge")
    check(f"Jedi conoce atributos reales del módulo os (obtuvo ejemplos: {results2[:5]})",
          any(r.startswith("ge") for r in results2))

    # --- nl2bash.py: reglas offline ---
    cases = [
        ("muestra el espacio en disco", "df -h"),
        ("lista los archivos", "ls -la"),
        ("cuánta ram tengo", "free -h"),
        ("crea una carpeta llamada proyectos", "mkdir -p proyectos"),
        ("busca el archivo llamado notas.txt", "find / -iname 'notas.txt' 2>/dev/null"),
        ("instala nmap", "sudo apt install -y nmap"),
        ("haz ping a google.com", "ping -c 4 google.com"),
        ("quién soy", "whoami"),
    ]
    for instruction, expected in cases:
        cmd, source = nl2bash.translate(instruction)
        check(f"NL2Bash: {instruction!r} -> {cmd!r} (esperado {expected!r})", cmd == expected)

    cmd_none, source_none = nl2bash.translate("blablabla instrucción sin sentido xyz123")
    check("NL2Bash devuelve None para instrucción no reconocida (sin API key)",
          cmd_none is None)

    # --- doc_generator.py (comentarios de funciones) ---
    doc_code = (
        "def calcular_total(precio, cantidad, descuento):\n"
        "    if descuento > precio:\n"
        "        raise ValueError('descuento invalido')\n"
        "    return precio * cantidad - descuento\n"
    )
    doc_tree = ast.parse(doc_code)
    doc_func = doc_tree.body[0]
    doc_comment = doc_generator.generate_comment(doc_code, doc_func)
    check(f"doc_generator menciona los parámetros (obtuvo {doc_comment!r})",
          "precio" in doc_comment and "cantidad" in doc_comment and "descuento" in doc_comment)
    check("doc_generator detecta que la función devuelve un valor",
          "Devuelve un resultado." in doc_comment)
    check("doc_generator detecta la excepción lanzada (ValueError)",
          "ValueError" in doc_comment)

    simple_code = "def saludar():\n    print('hola')\n"
    simple_func = ast.parse(simple_code).body[0]
    simple_comment = doc_generator.generate_comment(simple_code, simple_func)
    check(f"doc_generator maneja función sin argumentos (obtuvo {simple_comment!r})",
          simple_comment.strip().endswith(".") and "Devuelve un resultado." not in simple_comment)

    # already_commented_above(): detecta si ya hay un '#' justo encima.
    skip_lines = ["def ya_comentada():", "    pass"]
    commented_lines = ["# esto ya tiene comentario", "def ya_comentada():", "    pass"]
    check("already_commented_above detecta un comentario existente",
          doc_generator.already_commented_above(commented_lines, 2) is True)
    check("already_commented_above detecta que no hay comentario",
          doc_generator.already_commented_above(skip_lines, 1) is False)

    # --- doc_generator.py: ahora también clases y el resto de sentencias ---
    class_code = (
        "class Carrito(Base):\n"
        "    def agregar(self, item):\n"
        "        self.items.append(item)\n"
    )
    class_node = ast.parse(class_code).body[0]
    class_comment = doc_generator.generate_class_comment(class_node)
    check(f"generate_class_comment menciona la herencia y los métodos (obtuvo {class_comment!r})",
          "Base" in class_comment and "agregar" in class_comment)

    stmt_samples = {
        "if x > 0:\n    pass": ast.If,
        "for i in rango:\n    pass": (ast.For, ast.AsyncFor),
        "while activo:\n    pass": ast.While,
        "return 1": ast.Return,
        "x = 1": ast.Assign,
        "print(x)": ast.Expr,
        "import os": (ast.Import, ast.ImportFrom),
    }
    for snippet, expected_type in stmt_samples.items():
        stmt_node = ast.parse(snippet).body[0]
        description = doc_generator._describe_statement(stmt_node)
        check(f"_describe_statement genera una frase para {snippet!r} (obtuvo {description!r})",
              isinstance(description, str) and len(description) > 0 and description.endswith("."))

    # --- DocGenWorker end-to-end (sin Qt event loop: solo se llama run()) ---
    full_code = (
        "import os\n"
        "\n"
        "\n"
        "def calcular(a, b):\n"
        "    if a > b:\n"
        "        return a - b\n"
        "    return b - a\n"
        "\n"
        "\n"
        "class Contador:\n"
        "    def incrementar(self, n):\n"
        "        total = n + 1\n"
        "        return total\n"
    )
    worker = doc_generator.DocGenWorker(full_code)
    captured = {}
    worker.done.connect(lambda results: captured.setdefault("results", results))
    worker.run()  # se llama directo (sin start()) para no depender de un hilo real
    worker_results = captured.get("results", [])
    linenos_commented = {r[0] for r in worker_results}
    check(f"DocGenWorker comenta la función 'calcular' (línea 4) (obtuvo líneas {sorted(linenos_commented)})",
          4 in linenos_commented)
    check("DocGenWorker comenta la clase 'Contador'",
          10 in linenos_commented)
    check("DocGenWorker comenta también el 'if' dentro de la función",
          5 in linenos_commented)
    check("DocGenWorker comenta también la asignación dentro del método",
          12 in linenos_commented)
    check("DocGenWorker NO comenta dos veces la misma línea",
          len(linenos_commented) == len(worker_results))

    # --- free_llm.py (proveedores de IA gratuitos, sin claves reales) ---
    check("free_llm: sin ninguna clave en el entorno, has_any_provider_configured() es False",
          free_llm.has_any_provider_configured() is False)

    with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "clave-de-prueba"}):
        check("free_llm: con una clave en el entorno, has_any_provider_configured() es True",
              free_llm.has_any_provider_configured() is True)

        class _FakeResponse:
            def __init__(self, payload):
                self._payload = json.dumps(payload).encode("utf-8")

            def read(self):
                return self._payload

            def __enter__(self):
                return self

            def __exit__(self, *exc_info):
                return False

        def _fake_urlopen_ok(request, timeout=None):
            body = json.loads(request.data.decode("utf-8"))
            check("free_llm: el cuerpo de la petición incluye el modelo y los mensajes",
                  "model" in body and body["messages"][-1]["role"] == "user")
            return _FakeResponse({"choices": [{"message": {"content": "respuesta simulada"}}]})

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen_ok):
            text, source = free_llm.ask("sistema", "hola", max_tokens=10, timeout=1)
            check(f"free_llm.ask() devuelve el texto simulado (obtuvo {text!r})",
                  text == "respuesta simulada")
            check(f"free_llm.ask() identifica el proveedor usado (obtuvo {source!r})",
                  source is not None and "OpenRouter" in source)

        def _fake_urlopen_fail(request, timeout=None):
            raise urllib.error.URLError("sin conexión (simulado)")

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen_fail):
            text_fail, source_fail = free_llm.ask("sistema", "hola", max_tokens=10, timeout=1)
            check("free_llm.ask() devuelve (None, None) si todas las llamadas fallan",
                  text_fail is None and source_fail is None)

        # --- ask_with_usage(): igual que ask(), pero expone además el
        # campo 'usage' (tokens gastados) que reporte el proveedor, más
        # 'max_tokens' (el límite pedido), para la barra de progreso del
        # panel del Copiloto IA. ---
        def _fake_urlopen_with_usage(request, timeout=None):
            return _FakeResponse({
                "choices": [{"message": {"content": "respuesta con uso"}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 34, "total_tokens": 46},
            })

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen_with_usage):
            text_u, source_u, usage_u = free_llm.ask_with_usage("sistema", "hola", max_tokens=99, timeout=1)
            check(f"ask_with_usage() devuelve el texto simulado (obtuvo {text_u!r})",
                  text_u == "respuesta con uso")
            check(f"ask_with_usage() identifica el proveedor usado (obtuvo {source_u!r})",
                  source_u is not None and "OpenRouter" in source_u)
            check("ask_with_usage() incluye los tokens reportados por el proveedor",
                  usage_u.get("completion_tokens") == 34 and usage_u.get("total_tokens") == 46)
            check("ask_with_usage() agrega 'max_tokens' con el límite pedido en la llamada",
                  usage_u.get("max_tokens") == 99)

        def _fake_urlopen_no_usage(request, timeout=None):
            # Un proveedor que no reporta 'usage' en absoluto: no debe
            # reventar, y el dict solo trae 'max_tokens'.
            return _FakeResponse({"choices": [{"message": {"content": "sin usage"}}]})

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen_no_usage):
            text_nu, source_nu, usage_nu = free_llm.ask_with_usage("sistema", "hola", max_tokens=77, timeout=1)
            check("ask_with_usage() funciona aunque el proveedor no reporte 'usage'",
                  text_nu == "sin usage" and usage_nu == {"max_tokens": 77})

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen_fail):
            text_uf, source_uf, usage_uf = free_llm.ask_with_usage("sistema", "hola", max_tokens=10, timeout=1)
            check("ask_with_usage() devuelve (None, None, {}) si todas las llamadas fallan",
                  text_uf is None and source_uf is None and usage_uf == {})

        # --- Cambio automático de modelo cuando uno se queda sin cuota
        # gratuita (HTTP 429/402, o un 200 con 'error' de cuota en el
        # cuerpo) — ver free_llm._is_quota_error()/_mark_exhausted(). ---
        free_llm._exhausted_until.clear()
        primer_modelo = free_llm.PROVIDERS[0]["models"][0]
        segundo_modelo = free_llm.PROVIDERS[0]["models"][1]

        def _fake_urlopen_quota_then_ok(request, timeout=None):
            body = json.loads(request.data.decode("utf-8"))
            if body["model"] == primer_modelo:
                raise urllib.error.HTTPError(request.full_url, 429, "Too Many Requests", {}, None)
            return _FakeResponse({"choices": [{"message": {"content": f"ok {body['model']}"}}]})

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen_quota_then_ok):
            text_q, source_q = free_llm.ask("sistema", "hola", max_tokens=10, timeout=1)
            check(f"free_llm.ask(): si un modelo responde 429, cambia automáticamente al "
                  f"siguiente (obtuvo {source_q!r})",
                  text_q == f"ok {segundo_modelo}" and source_q == f"OpenRouter ({segundo_modelo})")
            check("free_llm.ask(): el modelo con 429 queda recordado como 'sin cuota'",
                  ("OpenRouter", primer_modelo) in free_llm._exhausted_until)

        llamados = []

        def _fake_urlopen_track_models(request, timeout=None):
            body = json.loads(request.data.decode("utf-8"))
            llamados.append(body["model"])
            if body["model"] == primer_modelo:
                raise urllib.error.HTTPError(request.full_url, 429, "Too Many Requests", {}, None)
            return _FakeResponse({"choices": [{"message": {"content": "ok"}}]})

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen_track_models):
            free_llm.ask("sistema", "hola", max_tokens=10, timeout=1)
            check("free_llm.ask(): la siguiente petición salta directo al modelo que ya "
                  "respondió, sin reintentar el que se sabe agotado",
                  llamados[0] != primer_modelo)

        free_llm._exhausted_until.clear()

        def _fake_urlopen_quota_sin_http_error(request, timeout=None):
            # Algunos routers (como FreeLLMAPI) avisan que se acabó la
            # cuota de un modelo con HTTP 200 y un campo 'error' en el
            # cuerpo, en vez de un código de error HTTP.
            body = json.loads(request.data.decode("utf-8"))
            if body["model"] == primer_modelo:
                return _FakeResponse({"error": {"message": "Rate limit exceeded for this model"}})
            return _FakeResponse({"choices": [{"message": {"content": "ok"}}]})

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen_quota_sin_http_error):
            text_q2, source_q2 = free_llm.ask("sistema", "hola", max_tokens=10, timeout=1)
            check("free_llm.ask(): un HTTP 200 con 'error: rate limit...' también se "
                  "reconoce como cuota agotada y cambia de modelo",
                  text_q2 == "ok" and ("OpenRouter", primer_modelo) in free_llm._exhausted_until)

        free_llm._exhausted_until.clear()

    # --- theme_manager.py: 8 temas, todos con las claves necesarias ---
    _REQUIRED_KEYS = [
        "label", "editor_bg", "editor_fg", "line_number_bg", "line_number_fg",
        "current_line_bg", "selection_bg", "sidebar_bg", "sidebar_fg",
        "sidebar_selected_bg", "tab_bg", "tab_fg", "tab_selected_bg",
        "tab_selected_fg", "dock_title_bg", "border", "terminal_bg",
        "terminal_fg", "terminal_input_fg", "button_bg", "button_hover_bg",
        "statusbar_bg", "statusbar_fg", "error_color", "warning_color", "syntax",
    ]
    _REQUIRED_SYNTAX_KEYS = [
        "keyword", "keyword_constant", "builtin", "function", "class",
        "string", "number", "operator", "comment", "punctuation", "text",
    ]
    names = theme_manager.theme_names()
    check(f"theme_manager.theme_names() devuelve 8 temas (obtuvo {len(names)})",
          len(names) == 8)
    for theme_key, _label in names:
        theme = theme_manager.get_theme(theme_key)
        missing = [k for k in _REQUIRED_KEYS if k not in theme]
        check(f"el tema '{theme_key}' tiene todas las claves de color necesarias"
              f"{'' if not missing else f' (faltan: {missing})'}",
              not missing)
        missing_syntax = [k for k in _REQUIRED_SYNTAX_KEYS if k not in theme.get("syntax", {})]
        check(f"el tema '{theme_key}' tiene todas las categorías de sintaxis necesarias"
              f"{'' if not missing_syntax else f' (faltan: {missing_syntax})'}",
              not missing_syntax)

    # --- Pygments: lexers para cada extensión soportada ---
    for fname in ["a.py", "a.js", "a.html", "a.css", "a.sh", "a.rs"]:
        try:
            lexer = get_lexer_for_filename(fname)
            tokens = list(lex("def x(): pass" if fname.endswith(".py") else "sample text", lexer))
            check(f"Pygments tokeniza {fname} ({lexer.name})", len(tokens) > 0)
        except Exception as exc:
            check(f"Pygments tokeniza {fname}: EXCEPCIÓN {exc}", False)

    # --- keywords.py: lenguajes nuevos (soporte multi-lenguaje) ---
    ts_kw = keywords.keywords_for_extension(".ts")
    check("'.ts' usa la lista TYPESCRIPT, no la de JavaScript a secas",
          "interface" in ts_kw and "type" in ts_kw)
    for ext, expected_sample in [
        (".c", "struct"), (".cpp", "class"), (".java", "public"),
        (".go", "func"), (".php", "function"), (".rb", "end"), (".sql", "SELECT"),
    ]:
        kw = keywords.keywords_for_extension(ext)
        check(f"keywords_for_extension('{ext}') incluye '{expected_sample}'",
              expected_sample in kw)
    check("una extensión desconocida cae al genérico (no está vacío)",
          len(keywords.keywords_for_extension(".xyz_no_existe")) > 0)

    # --- run_commands.py: construcción del comando de "Ejecutar" (F5) ---
    run_cases = [
        (".py", "python3 "), (".sh", "bash "), (".js", "node "),
        (".ts", "tsc "), (".rb", "ruby "), (".php", "php "),
        (".pl", "perl "), (".go", "go run "), (".rs", "rustc "),
        (".c", "gcc "), (".cpp", "g++ "), (".java", "javac "),
    ]
    for ext, expected_prefix in run_cases:
        cmd = run_commands.build_run_command(ext, f"/tmp/programa{ext}")
        check(f"build_run_command('{ext}') arma un comando con '{expected_prefix.strip()}'",
              bool(cmd) and expected_prefix in cmd)
    check("build_run_command con extensión no soportada devuelve None",
          run_commands.build_run_command(".xyz", "/tmp/a.xyz") is None)
    check("RUN_LANGUAGE_NAMES tiene un nombre legible para cada extensión soportada",
          all(ext in run_commands.RUN_LANGUAGE_NAMES for ext, _ in run_cases))

    # --- formatter.py: formateadores por lenguaje (solo si el binario externo
    # está instalado; si no, se comprueba el mensaje de "instala X") ---
    fmt_cases = [
        (".json", '{"b":2,"a":1}', None, lambda out: '"b": 2' in out),
        (".js", "const x={a:1};", "prettier", lambda out: "{ a: 1 }" in out),
        (".css", "a{color:red}", "prettier", lambda out: "color: red" in out),
        (".c", "int main(){return 0;}", "clang-format", lambda out: "int main()" in out),
        (".go", "package main\nfunc main(){\n}\n", "gofmt", lambda out: "func main()" in out),
        (".rs", "fn main(){}", "rustfmt", lambda out: "fn main()" in out),
    ]
    for ext, code, binary, ok_check in fmt_cases:
        formatted, error = formatter.format_code(code, f"archivo{ext}")
        if binary is not None and _shutil.which(binary) is None:
            check(f"formatter '{ext}' sin '{binary}' instalado da un mensaje claro de instalación",
                  formatted is None and binary in (error or ""))
        else:
            check(f"formatter '{ext}' formatea correctamente (binario disponible)",
                  formatted is not None and ok_check(formatted))
    bad_formatted, bad_error = formatter.format_code("{invalido", "a.json")
    check("formatter '.json' con JSON inválido da un error claro (no crashea)",
          bad_formatted is None and bool(bad_error))
    none_formatted, none_error = formatter.format_code("x", "a.xyz_no_existe")
    check("formatter con extensión no soportada da un mensaje claro (no crashea)",
          none_formatted is None and "no soporta" in (none_error or ""))

    # --- flowchart_generic.py: diagrama de flujo "genérico" para lenguajes
    # tipo C (JS/TS, C/C++, Java, Go, PHP) ---
    js_sample = (
        "function clasificar(x) {\n"
        "    if (x > 0) {\n"
        "        return 1;\n"
        "    } else {\n"
        "        return -1;\n"
        "    }\n"
        "}\n"
    )
    funcs = flowchart_generic.list_functions_generic(js_sample)
    check("list_functions_generic encuentra 'clasificar' en código JS",
          "clasificar" in funcs)
    dot = flowchart_generic.build_flowchart_generic(js_sample, "clasificar")
    src = dot.source
    check("build_flowchart_generic incluye la condición del if",
          "x > 0" in src)
    check("build_flowchart_generic distingue la rama 'Sí' de la rama 'No'",
          "Sí" in src and "No" in src)
    check("build_flowchart_generic incluye ambos 'return'",
          "return 1" in src and "return -1" in src)
    for ext in [".ts", ".c", ".cpp", ".java", ".go", ".php"]:
        check(f"'{ext}' está en GENERIC_FLOWCHART_EXTS",
              ext in flowchart_generic.GENERIC_FLOWCHART_EXTS)

    # --- ai_copilot.py: "Explicar código" y "Corregir código" con IA ---
    for key in ("OPENROUTER_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "HF_API_TOKEN"):
        os.environ.pop(key, None)
    r = ai_copilot.explain_code("def f(): pass")
    check("explain_code sin ninguna clave de IA configurada da un mensaje claro (no excepción)",
          r.ok is False and "clave gratuita" in r.error)
    r = ai_copilot.fix_code("   ")
    check("fix_code con código vacío da un mensaje claro",
          r.ok is False and "No hay código" in r.error)

    with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "clave-de-prueba"}):
        _usage_demo = {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30, "max_tokens": 500}
        with mock.patch.object(
            free_llm, "ask_with_usage",
            return_value=("Esta función no hace nada.", "OpenRouter (modelo-x)", _usage_demo),
        ):
            r = ai_copilot.explain_code("def f(): pass")
            check("explain_code devuelve el texto y el proveedor cuando la IA responde",
                  r.ok and "no hace nada" in r.text and r.provider == "OpenRouter (modelo-x)")
            check("explain_code expone la info de uso de tokens (para la barra de progreso)",
                  r.usage == _usage_demo)

        fake_fix = (
            "EXPLICACIÓN:\nFaltaba el valor de retorno.\n\n"
            "CÓDIGO CORREGIDO:\n```python\ndef f():\n    return None\n```"
        )
        with mock.patch.object(
            free_llm, "ask_with_usage",
            return_value=(fake_fix, "Groq (modelo-y)", {"max_tokens": 1800}),
        ):
            r = ai_copilot.fix_code("def f(): pass")
            check("fix_code separa la explicación del código corregido",
                  r.ok and "Faltaba el valor de retorno" in r.text)
            check("fix_code quita el ```fence``` del código corregido extraído",
                  r.corrected_code == "def f():\n    return None")

        with mock.patch.object(
            free_llm, "ask_with_usage",
            return_value=("Todo bien, sin cambios.", "Groq (modelo-y)", {"max_tokens": 1800}),
        ):
            r = ai_copilot.fix_code("def f(): return 1")
            check("fix_code sin el marcador 'CÓDIGO CORREGIDO' no inventa un código corregido",
                  r.ok and r.corrected_code is None)

        with mock.patch.object(free_llm, "ask_with_usage", return_value=(None, None, {})):
            r = ai_copilot.explain_code("def f(): pass")
            check("explain_code cuando fallan todos los proveedores da un mensaje claro",
                  r.ok is False and "no se pudo contactar" in r.error.lower())

        # --- ask_question(): el chat libre del copiloto (puede o no
        # tener código de contexto; a diferencia de explain_code/fix_code
        # no exige ningún formato particular en la respuesta).
        with mock.patch.object(
            free_llm, "ask_with_usage",
            return_value=("Imprime 'hola' en pantalla.", "OpenRouter (modelo-x)", {"max_tokens": 700}),
        ) as _mock_ask:
            r = ai_copilot.ask_question("print('hola')", "test.py", "¿qué hace esto?")
            check("ask_question devuelve el texto y el proveedor cuando la IA responde",
                  r.ok and "Imprime" in r.text and r.provider == "OpenRouter (modelo-x)")
            _sent = _mock_ask.call_args.kwargs["user_content"]
            check("ask_question incluye el código y la pregunta en el contenido enviado",
                  "print('hola')" in _sent and "¿qué hace esto?" in _sent)

        with mock.patch.object(
            free_llm, "ask_with_usage",
            return_value=("Usa 'pip install nombre'.", "Groq (modelo-y)", {}),
        ) as _mock_ask2:
            r = ai_copilot.ask_question("", "", "¿cómo instalo un paquete?")
            check("ask_question funciona sin código de contexto (pregunta general)", r.ok)
            _sent2 = _mock_ask2.call_args.kwargs["user_content"]
            check("ask_question sin código no agrega una sección de código vacía",
                  "Código actual" not in _sent2)

        r = ai_copilot.ask_question("algo", "a.py", "   ")
        check("ask_question con un mensaje vacío da un mensaje claro (no lo envía)",
              r.ok is False and "mensaje" in r.error.lower())

        with mock.patch.object(free_llm, "ask_with_usage", return_value=(None, None, {})):
            r = ai_copilot.ask_question("algo", "a.py", "¿por qué falla?")
            check("ask_question cuando fallan todos los proveedores da un mensaje claro",
                  r.ok is False and "no se pudo contactar" in r.error.lower())

        # --- ask_question() estilo "Claude Code": si hay código de
        # contexto y lo que pide el usuario implica editarlo, la IA
        # responde con el mismo formato EXPLICACIÓN/CÓDIGO CORREGIDO que
        # fix_code, y se extrae corrected_code igual que allí.
        fake_chat_edit = (
            "EXPLICACIÓN:\nAgregué el manejo de la excepción.\n\n"
            "CÓDIGO CORREGIDO:\n```python\ndef f():\n    try:\n        return 1 / 0\n"
            "    except ZeroDivisionError:\n        return None\n```"
        )
        with mock.patch.object(
            free_llm, "ask_with_usage",
            return_value=(fake_chat_edit, "OpenRouter (modelo-x)", {"max_tokens": 1800}),
        ):
            r = ai_copilot.ask_question("def f():\n    return 1 / 0\n", "a.py",
                                         "agrégale manejo de excepciones")
            check("ask_question puede proponer una edición de código cuando el chat lo pide",
                  r.ok and r.corrected_code == (
                      "def f():\n    try:\n        return 1 / 0\n"
                      "    except ZeroDivisionError:\n        return None"
                  ))
            check("ask_question separa la explicación del código corregido en el chat",
                  "manejo de la excepción" in r.text)

        with mock.patch.object(
            free_llm, "ask_with_usage",
            return_value=("Es una función que divide por cero y falla.", "OpenRouter (modelo-x)", {}),
        ):
            r = ai_copilot.ask_question("def f():\n    return 1 / 0\n", "a.py", "¿qué hace esto?")
            check("ask_question para una pregunta normal (que no pide editar) sigue devolviendo "
                  "texto libre, sin corrected_code",
                  r.ok and r.corrected_code is None and "divide por cero" in r.text)

        with mock.patch.object(
            free_llm, "ask_with_usage",
            return_value=("Respuesta general.", "Gemini (modelo-z)", {}),
        ) as _mock_ask3:
            r = ai_copilot.ask_question("", "", "¿cómo instalo python?")
            check("ask_question sin código de contexto nunca intenta extraer corrected_code "
                  "(no tiene sentido editar lo que no existe)",
                  r.ok and r.corrected_code is None)

    with mock.patch.dict(os.environ, {}, clear=False):
        for _env in ai_settings.PROVIDER_ENV_VARS.values():
            os.environ.pop(_env, None)
        r = ai_copilot.ask_question("algo", "a.py", "¿por qué falla?")
        check("ask_question sin ninguna clave de IA configurada da un mensaje claro (no excepción)",
              r.ok is False and "clave gratuita" in r.error)

    # --- ai_settings.py + free_llm.py: registrar claves desde la interfaz
    # (Configuración... -> "Copiloto de IA"), incluido un proveedor
    # "personalizado" (router unificado compatible con OpenAI, p. ej.
    # FreeLLMAPI). Para esta prueba, en vez de instanciar un QSettings real
    # (que es lo único de este archivo que tocaría Qt — test_logic.py
    # está pensado para NO depender de QApplication/Qt GUI), se reemplaza
    # el backend de almacenamiento por un diccionario en memoria: prueba
    # la misma lógica sin tocar nunca la configuración real del usuario ni
    # requerir Qt para esta sección.
    class _FakeQSettingsValue:
        def __init__(self, store):
            self._store = store

        def value(self, key, default=""):
            return self._store.get(key, default)

        def setValue(self, key, value):
            self._store[key] = value

    _fake_settings_store = {}
    _settings_patcher = mock.patch.object(
        ai_settings, "_settings", lambda: _FakeQSettingsValue(_fake_settings_store)
    )
    _settings_patcher.start()

    for _env in ai_settings.PROVIDER_ENV_VARS.values():
        os.environ.pop(_env, None)
    ai_settings.save_provider_keys({})
    ai_settings.save_custom_provider("", "", "", "")
    check("sin ninguna clave configurada, has_any_provider_configured() es False",
          free_llm.has_any_provider_configured() is False)

    ai_settings.save_provider_keys({"openrouter": "clave-de-prueba-gui"})
    check("una clave guardada en Configuración... no se aplica sola, sin apply_provider_keys_to_environment()",
          free_llm.has_any_provider_configured() is False)
    ai_settings.apply_provider_keys_to_environment()
    check("apply_provider_keys_to_environment() vuelca la clave guardada a os.environ",
          os.environ.get("OPENROUTER_API_KEY") == "clave-de-prueba-gui")
    check("...y entonces has_any_provider_configured() pasa a ser True",
          free_llm.has_any_provider_configured() is True)
    os.environ.pop("OPENROUTER_API_KEY", None)
    ai_settings.save_provider_keys({})

    ai_settings.save_custom_provider(
        "FreeLLMAPI", "http://localhost:3001/v1/chat/completions", "clave-unificada", "auto",
    )
    check("con un proveedor personalizado configurado, has_any_provider_configured() es True",
          free_llm.has_any_provider_configured() is True)
    providers = free_llm._all_providers()
    check("el proveedor personalizado se prueba PRIMERO (antes que los 4 fijos)",
          providers[0]["name"] == "FreeLLMAPI"
          and providers[0]["base_url"] == "http://localhost:3001/v1/chat/completions"
          and providers[0]["models"] == ["auto"])

    with mock.patch.object(free_llm, "_call_chat_completions", return_value="respuesta del router unificado"):
        text, source = free_llm.ask("sistema", "hola")
        check("ask() usa el proveedor personalizado cuando está configurado",
              text == "respuesta del router unificado" and source == "FreeLLMAPI (auto)")

    with mock.patch.object(free_llm, "_call_chat_completions", return_value="OK"):
        ok, msg = free_llm.test_endpoint("http://localhost:3001/v1/chat/completions", "clave", "auto")
        check("test_endpoint() reporta éxito cuando el endpoint responde", ok and msg == "OK")

    import urllib.error as _urllib_error

    def _raise_401(*a, **k):
        raise _urllib_error.HTTPError("url", 401, "Unauthorized", {}, None)

    with mock.patch.object(free_llm, "_call_chat_completions", side_effect=_raise_401):
        ok2, msg2 = free_llm.test_endpoint("http://localhost:3001/v1/chat/completions", "clave-mala", "auto")
        check("test_endpoint() reporta el código HTTP del error (no crashea)",
              not ok2 and "401" in msg2)

    ok3, msg3 = free_llm.test_endpoint("", "", "auto")
    check("test_endpoint() sin URL/clave da un mensaje claro",
          not ok3 and "Falta" in msg3)

    # --- Varios modelos para el proveedor personalizado (separados por
    # coma en el campo "Modelo(s)" de Configuración...), probados en
    # orden hasta que uno responda, igual que ya hacen los 4 proveedores
    # fijos con su propia lista de modelos de respaldo. ---
    check("parse_model_list('') usa ['auto'] por defecto",
          free_llm.parse_model_list("") == ["auto"])
    check("parse_model_list(None) usa ['auto'] por defecto",
          free_llm.parse_model_list(None) == ["auto"])
    check("parse_model_list separa por coma, ignora espacios y entradas vacías",
          free_llm.parse_model_list("a, b ,, c") == ["a", "b", "c"])

    _model_calls = []

    def _fake_call_models(base_url, api_key, model, system_prompt, user_content, max_tokens, timeout):
        _model_calls.append(model)
        if model == "modelo-malo":
            raise Exception("no soportado")
        return "OK"

    with mock.patch.object(free_llm, "_call_chat_completions", side_effect=_fake_call_models):
        ok4, msg4, model_used = free_llm.test_endpoint_models(
            "http://localhost:3001/v1/chat/completions", "clave", "modelo-malo, modelo-bueno",
        )
        check("test_endpoint_models prueba los modelos en orden hasta que uno responde",
              ok4 and model_used == "modelo-bueno" and _model_calls == ["modelo-malo", "modelo-bueno"])

    with mock.patch.object(free_llm, "_call_chat_completions", side_effect=Exception("siempre falla")):
        ok5, msg5, model_used5 = free_llm.test_endpoint_models(
            "http://localhost:3001/v1/chat/completions", "clave", "a, b",
        )
        check("test_endpoint_models, si todos los modelos fallan, reporta el error del último",
              not ok5 and model_used5 == "b")

    # --- list_available_models(): consultar el endpoint '/models' del
    # router para NO tener que escribir cada identificador de modelo a
    # mano (botón "Obtener modelos disponibles" de Configuración...). ---
    check("_models_endpoint_from_chat_url deriva /models a partir de /chat/completions",
          free_llm._models_endpoint_from_chat_url(
              "http://localhost:3001/v1/chat/completions") == "http://localhost:3001/v1/models")
    check("_models_endpoint_from_chat_url tolera una barra final",
          free_llm._models_endpoint_from_chat_url(
              "http://localhost:3001/v1/chat/completions/") == "http://localhost:3001/v1/models")
    check("_models_endpoint_from_chat_url, sin ese sufijo, solo agrega /models",
          free_llm._models_endpoint_from_chat_url("http://x/custom") == "http://x/custom/models")

    # normalize_chat_completions_url(): admite que el usuario escriba solo
    # la URL BASE de su router (sin el sufijo '/v1/chat/completions'),
    # tanto para las llamadas de chat como para listar modelos.
    check("normalize_chat_completions_url completa una URL base 'pelada'",
          free_llm.normalize_chat_completions_url("http://localhost:3001")
          == "http://localhost:3001/v1/chat/completions")
    check("normalize_chat_completions_url tolera una barra final en la URL base",
          free_llm.normalize_chat_completions_url("http://localhost:3001/")
          == "http://localhost:3001/v1/chat/completions")
    check("normalize_chat_completions_url completa una URL que ya trae '/v1'",
          free_llm.normalize_chat_completions_url("http://localhost:3001/v1")
          == "http://localhost:3001/v1/chat/completions")
    check("normalize_chat_completions_url deja intacta una URL ya completa",
          free_llm.normalize_chat_completions_url("http://localhost:3001/v1/chat/completions")
          == "http://localhost:3001/v1/chat/completions")
    check("normalize_chat_completions_url('') no revienta",
          free_llm.normalize_chat_completions_url("") == "")

    def _fake_urlopen_models_html(request, timeout=None):
        class _FakeHtmlResponse:
            def read(self_inner):
                return b"<!DOCTYPE html><html>...</html>"
            def __enter__(self_inner):
                return self_inner
            def __exit__(self_inner, *a):
                return False
        return _FakeHtmlResponse()

    with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen_models_html):
        ok5c, msg5c = free_llm.list_available_models(
            "http://localhost:3001/v1/chat/completions", "clave",
        )
        check("list_available_models() con una respuesta no-JSON (p. ej. HTML) da un "
              "mensaje claro en vez del error crudo de json.loads",
              not ok5c and "no respondió con JSON" in msg5c)

    ok6, result6 = free_llm.list_available_models("", "clave")
    check("list_available_models() sin URL da un mensaje claro (no excepción)",
          not ok6 and "Falta" in result6)

    class _FakeModelsResponse:
        def __init__(self, payload):
            self._payload = json.dumps(payload).encode("utf-8")

        def read(self):
            return self._payload

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

    def _fake_urlopen_models(request, timeout=None):
        check("list_available_models() consulta la URL de /models derivada de /chat/completions",
              request.full_url == "http://localhost:3001/v1/models")
        return _FakeModelsResponse({"data": [
            {"id": "gpt-4o-mini"}, {"id": "auto"}, {"id": "gpt-4o-mini"},  # repetido a propósito
        ]})

    with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen_models):
        ok7, models7 = free_llm.list_available_models(
            "http://localhost:3001/v1/chat/completions", "clave-de-prueba",
        )
        check(f"list_available_models() devuelve los ids sin duplicar, ordenados (obtuvo {models7!r})",
              ok7 and models7 == ["auto", "gpt-4o-mini"])

    # list_available_models() con una URL base "pelada" (sin el sufijo
    # '/v1/chat/completions'): debe armar sola la ruta completa de
    # '/models' vía normalize_chat_completions_url() + _models_endpoint...
    def _fake_urlopen_models_url_pelada(request, timeout=None):
        check("list_available_models() arma /v1/models a partir de una URL base pelada",
              request.full_url == "http://localhost:3001/v1/models")
        return _FakeModelsResponse({"data": [{"id": "auto"}]})

    with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen_models_url_pelada):
        ok5b, models5b = free_llm.list_available_models("http://localhost:3001", "clave")
        check("list_available_models() funciona con una URL base pelada",
              ok5b and models5b == ["auto"])

    def _fake_urlopen_models_vacio(request, timeout=None):
        return _FakeModelsResponse({"data": []})

    with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen_models_vacio):
        ok8, msg8 = free_llm.list_available_models(
            "http://localhost:3001/v1/chat/completions", "clave-de-prueba",
        )
        check("list_available_models() con una lista vacía da un mensaje claro",
              not ok8 and "ningún modelo" in msg8)

    def _fake_urlopen_models_mal_formado(request, timeout=None):
        return _FakeModelsResponse({"no_es_data": []})

    with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen_models_mal_formado):
        ok9, msg9 = free_llm.list_available_models(
            "http://localhost:3001/v1/chat/completions", "clave-de-prueba",
        )
        check("list_available_models() con una respuesta sin 'data' no revienta",
              not ok9 and "formato esperado" in msg9)

    # Limpieza final: deja el entorno sin claves y restaura el backend real
    # de ai_settings (el diccionario en memoria deja de usarse).
    for _env in ai_settings.PROVIDER_ENV_VARS.values():
        os.environ.pop(_env, None)
    _settings_patcher.stop()

    print()
    if failures:
        print(f"=== {len(failures)} PRUEBA(S) FALLARON ===")
        for f in failures:
            print(" -", f)
        sys.exit(1)
    else:
        print("=== TODAS LAS PRUEBAS DE LÓGICA PASARON ===")
        sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
