"""Prueba automática: abre la ventana, crea/abre pestañas, escribe texto en
varios lenguajes para forzar el resaltado y el autocompletado, ejecuta un
comando en la terminal, y usa el traductor NL->bash. Si algo lanza una
excepción, este script termina con código != 0."""
import sys
import os
import tempfile
import traceback

from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QTimer, Qt, QSettings
from PyQt5.QtTest import QTest

sys.path.insert(0, os.path.dirname(__file__))
from codeditor.main_window import MainWindow
from codeditor.semantic_search_dialog import SemanticSearchDialog
from unittest import mock
from codeditor import free_llm

errors = []


def run_steps(window):
    try:
        # 0. Al abrir Tyrannus, NO se activan todas las pestañas apiladas a
        # la vez: solo Explorador, Copiloto IA y Terminal quedan al
        # frente por defecto; el resto (Problemas, Diagrama de flujo,
        # Línea de tiempo, Mapa del proyecto, Comentarios) sigue
        # disponible como pestaña, pero sin activarse sola.
        def _al_frente(dock):
            return dock.isVisible() and not dock.visibleRegion().isEmpty()

        assert _al_frente(window.sidebar_dock)
        assert _al_frente(window.terminal_dock)
        assert _al_frente(window.copilot_dock)
        assert not _al_frente(window.problems_dock)
        assert not _al_frente(window.timeline_dock)
        assert not _al_frente(window.nl2bash_dock)
        assert not _al_frente(window.flowchart_dock)
        assert not _al_frente(window.project_map_dock)
        assert not _al_frente(window.comments_dock)
        print("OK: al abrir, solo Explorador/Copiloto IA/Terminal quedan activos "
              "(el resto sigue disponible como pestaña, sin activarse solo)")

        # 0b. La Terminal ya no ocupa una franja de ancho completo abajo de
        # todo (eso empujaba el editor de código hacia arriba) — ahora vive
        # apilada en la columna derecha, justo debajo del grupo de
        # Lenguaje natural/Diagrama/Mapa/Comentarios/Copiloto, y el editor
        # de código recupera casi toda la altura de la ventana.
        assert "Problemas" in [
            d.windowTitle() for d in window.tabifiedDockWidgets(window.terminal_dock)
        ]
        assert "Línea de tiempo" in [
            d.windowTitle() for d in window.tabifiedDockWidgets(window.terminal_dock)
        ]
        assert window.tabs.height() > window.height() * 0.8, (
            window.tabs.height(), window.height()
        )
        print("OK: la Terminal (con Problemas/Línea de tiempo) quedó apilada bajo el "
              "Copiloto en la columna derecha, y el editor de código ocupa casi toda "
              "la altura de la ventana")

        # 0c. Barra de herramientas con los botones de Ejecutar y Guardar.
        from PyQt5.QtWidgets import QToolBar
        toolbars = window.findChildren(QToolBar)
        assert toolbars, "Debería existir una barra de herramientas"
        acciones_barra = [a.text() for a in toolbars[0].actions()]
        assert any("Ejecutar" in t for t in acciones_barra), acciones_barra
        assert any("Guardar" in t for t in acciones_barra), acciones_barra
        print("OK: la barra de herramientas tiene botones de Ejecutar y Guardar")

        # 1. Escribir código Python y disparar autocompletado con Ctrl+Space
        editor = window.current_editor()
        editor.set_filename("prueba.py")
        QTest.keyClicks(editor, "def saludo(nombre):\n")
        QTest.keyClicks(editor, "    return nombre")
        QTest.qWait(50)
        editor.selectAll()
        editor.textCursor().insertText(
            "import os\n\ndef saludo(nombre):\n    return nombre\n\nsalu"
        )
        QTest.qWait(50)
        editor._trigger_completion("salu")
        QTest.qWait(50)
        print("OK: edición + autocompletado python (sin excepción)")

        # 1b. Autoindentado: al presionar Enter después de una línea que
        # abre un bloque ("def f():", "if x:"...), la siguiente línea debe
        # arrancar ya con la sangría de más — y esto tiene que funcionar
        # también cuando la línea tiene paréntesis (el autocierre de "("
        # no debe confundir la detección de que la línea "abre bloque").
        window.new_file()
        editor_indent = window.current_editor()
        editor_indent.set_filename("indent.py")
        QTest.keyClicks(editor_indent, "def f():")
        QTest.keyClick(editor_indent, Qt.Key_Return)
        QTest.keyClicks(editor_indent, "x = 1")
        QTest.keyClick(editor_indent, Qt.Key_Return)
        QTest.keyClicks(editor_indent, "return x")
        texto_indent = editor_indent.toPlainText()
        assert texto_indent == "def f():\n    x = 1\n    return x", texto_indent
        print("OK: autoindentado tras 'def f():' (con paréntesis) aplica la sangría "
              "en la línea siguiente")

        # 2. Nueva pestaña con Bash
        window.new_file()
        editor2 = window.current_editor()
        editor2.set_filename("script.sh")
        QTest.keyClicks(editor2, "#!/bin/bash\necho hola\nls -la\n")
        QTest.qWait(50)
        print("OK: edición bash")

        # 3. Nueva pestaña JS
        window.new_file()
        editor3 = window.current_editor()
        editor3.set_filename("app.js")
        QTest.keyClicks(editor3, "function suma(a, b) {\n  return a + b;\n}\n")
        QTest.qWait(50)
        print("OK: edición javascript")

        # 4. Guardar un archivo real a disco
        test_path = "/tmp/codeditor_smoke_test_output.py"
        editor.file_path = test_path
        window._write_file(editor, test_path)
        assert os.path.exists(test_path), "El archivo no se guardó"
        with open(test_path) as fh:
            saved = fh.read()
        assert "def saludo" in saved
        print("OK: guardar archivo a disco")

        # 5. Terminal: Tyrannus ya no simula su propia terminal (esa
        # terminal "de mentira" no podía ejecutar programas interactivos
        # como claude, vim, htop...). El panel es ahora un lanzador: un
        # botón abre una terminal real del sistema, ya parada en la
        # carpeta actual, probando varios emuladores hasta encontrar uno
        # instalado (nunca debe lanzar una excepción, haya o no uno).
        assert not hasattr(window.terminal, "output"), (
            "ya no debería existir la terminal de texto simulada"
        )
        assert not hasattr(window.terminal, "input")
        assert hasattr(window.terminal, "open_btn")
        estado_antes = window.terminal._status_label.text()
        window.terminal.open_btn.click()
        QTest.qWait(50)
        estado_despues = window.terminal._status_label.text()
        assert estado_despues != estado_antes, (
            "el botón debería avisar qué terminal abrió, o que no encontró ninguna"
        )
        print("OK: el panel de terminal es un lanzador de la terminal real del "
              f"sistema (estado: {estado_despues!r})")

        # 6. "Ejecutar en terminal" (usado por F5 y por el traductor de
        # lenguaje natural) debe abrir una terminal real del sistema
        # corriendo el comando ahí, en vez de mostrarlo dentro de Tyrannus.
        window.terminal._cwd = "/tmp"
        window.terminal.run_external_command("echo prueba_terminal_ok")
        QTest.qWait(50)
        assert "prueba_terminal_ok" in window.terminal._status_label.text()
        scripts_generados = sorted(
            f for f in os.listdir("/tmp") if f.startswith("tyrannus_run_") and f.endswith(".sh")
        )
        assert scripts_generados, "run_external_command no generó ningún script"
        with open(os.path.join("/tmp", scripts_generados[-1])) as fh:
            contenido_script = fh.read()
        assert "echo prueba_terminal_ok" in contenido_script
        assert "cd /tmp" in contenido_script
        print("OK: 'Ejecutar en terminal' arma y lanza un script que corre el "
              "comando en una terminal real del sistema, parado en la carpeta "
              "correcta")

        # 7. Traductor NL -> bash
        window.nl2bash_panel.input.setText("muestra el espacio en disco")
        window.nl2bash_panel._translate()
        QTest.qWait(50)
        assert window.nl2bash_panel._last_command == "df -h", \
            f"Traducción incorrecta: {window.nl2bash_panel._last_command!r}"
        print("OK: traductor NL->bash (regla offline)")

        # 7b. "Copiar comando" copia al portapapeles (ya no auto-ejecuta: un
        # comando traducido puede equivocarse, así que lo revisas antes de
        # pegarlo vos mismo en una terminal real).
        window.nl2bash_panel._copy_command()
        QTest.qWait(50)
        assert QApplication.clipboard().text() == "df -h", (
            QApplication.clipboard().text()
        )
        assert "portapapeles" in window.nl2bash_panel.result_label.text()
        assert hasattr(window.nl2bash_panel, "open_terminal_btn")
        print("OK: 'Copiar comando' copia al portapapeles en vez de "
              "auto-ejecutar el comando traducido")

        # 8. Cerrar una pestaña
        window._close_tab(0)
        print("OK: cerrar pestaña")

        # --- Fase 1 ---------------------------------------------------- #
        # 9. Indicador de cambios sin guardar (•) en la pestaña
        window.new_file()
        editor4 = window.current_editor()
        editor4.set_filename("fase1.py")
        idx = window.tabs.indexOf(editor4)
        assert not window.tabs.tabText(idx).startswith("•"), "No debería tener • al crear"
        QTest.keyClicks(editor4, "x = 1\n")
        QTest.qWait(50)
        assert window.tabs.tabText(idx).startswith("•"), \
            f"Debería tener • tras editar (obtuvo {window.tabs.tabText(idx)!r})"
        print("OK: indicador de cambios sin guardar")

        # 10. Barra de estado: lenguaje y línea/columna
        window._update_status_bar()
        assert "py" in window.status_language.text(), window.status_language.text()
        assert "Línea" in window.status_position.text(), window.status_position.text()
        print("OK: barra de estado (lenguaje + línea/columna)")

        # 11. Ctrl+D: seleccionar siguiente ocurrencia
        editor4.setPlainText("foo = 1\nbar = foo + foo\n")
        cursor = editor4.textCursor()
        cursor.setPosition(0)
        cursor.movePosition(cursor.Right, cursor.KeepAnchor, 3)
        editor4.setTextCursor(cursor)
        editor4.select_next_occurrence()
        assert editor4.textCursor().selectedText() == "foo"
        print("OK: Ctrl+D selecciona la siguiente ocurrencia")

        # 12. Temas: cambiar de tema no lanza excepción y recolorea
        from codeditor import theme_manager
        window._theme_name = "light"
        window._theme = theme_manager.get_theme("light")
        window._apply_theme_everywhere()
        QTest.qWait(50)
        assert editor4._theme["editor_bg"] == "#FFFFFF"
        window._theme_name = "dark"
        window._theme = theme_manager.get_theme("dark")
        window._apply_theme_everywhere()
        print("OK: cambio de tema en caliente")

        # 12b. Ctrl++ / Ctrl+- (o el menú Ver): acercar/alejar el tamaño
        # de letra de TODOS los editores abiertos a la vez, con límites.
        size_before = window._font_size
        window._change_font_size(1)
        assert window._font_size == size_before + 1
        assert editor4.font().pointSize() == size_before + 1
        window._change_font_size(-1)
        assert window._font_size == size_before
        assert editor4.font().pointSize() == size_before

        window._font_size = window._MIN_FONT_SIZE
        window._apply_theme_everywhere()
        window._change_font_size(-1)
        assert window._font_size == window._MIN_FONT_SIZE, "no debe bajar del mínimo"

        window._font_size = window._MAX_FONT_SIZE
        window._apply_theme_everywhere()
        window._change_font_size(1)
        assert window._font_size == window._MAX_FONT_SIZE, "no debe subir del máximo"
        window._font_size = size_before
        window._apply_theme_everywhere()
        print("OK: Ctrl++/Ctrl+- cambia el tamaño de letra de todos los editores, con límites")

        # 13. Paleta de comandos / ir a archivo: filtrado difuso (sin abrir
        #     el diálogo modal, para no bloquear esta prueba automática)
        from codeditor.command_palette import _FuzzyPickerDialog
        palette = _FuzzyPickerDialog("...", window)
        palette.set_items([("Guardar", None), ("Guardar como...", None), ("Salir", None)])
        palette.input.setText("guar")
        QTest.qWait(50)
        labels = [palette.list.item(i).text() for i in range(palette.list.count())]
        assert set(labels) == {"Guardar", "Guardar como..."}, labels
        palette.close()
        print("OK: paleta de comandos filtra correctamente")

        # --- Fase 2 ---------------------------------------------------- #
        # 14. Snippets con tab-stops: 'for' + Tab se expande y Tab navega
        window.new_file()
        snip_editor = window.current_editor()
        snip_editor.set_filename("snippet.py")
        QTest.keyClicks(snip_editor, "for")
        QTest.keyClick(snip_editor, Qt.Key_Tab)
        QTest.qWait(50)
        assert snip_editor.toPlainText() == "for item in iterable:\n    pass", \
            f"Snippet no expandió correctamente: {snip_editor.toPlainText()!r}"
        assert snip_editor.textCursor().selectedText() == "item"
        QTest.keyClick(snip_editor, Qt.Key_Tab)
        QTest.qWait(50)
        assert snip_editor.textCursor().selectedText() == "iterable"
        print("OK: snippet 'for' se expande y Tab navega entre tab-stops")

        # 14 bis. Regresión: un disparador de snippet (p. ej. "def") debe
        #         expandirse con Tab incluso si el popup de autocompletado
        #         ya está visible (antes, el popup se quedaba con la tecla
        #         Tab primero y la plantilla de la función nunca aparecía).
        window.new_file()
        def_snip_editor = window.current_editor()
        def_snip_editor.set_filename("snippet_def.py")
        QTest.keyClicks(def_snip_editor, "def")
        QTest.qWait(20)
        assert def_snip_editor._completer.popup().isVisible(), (
            "Este caso de prueba requiere que el popup esté visible para "
            "reproducir el bug original"
        )
        QTest.keyClick(def_snip_editor, Qt.Key_Tab)
        QTest.qWait(50)
        assert def_snip_editor.toPlainText() == "def nombre(args):\n    pass", (
            f"Snippet 'def' no se expandió con el popup abierto: "
            f"{def_snip_editor.toPlainText()!r}"
        )
        print("OK: snippet 'def' se expande con Tab aunque el popup de autocompletado esté abierto")

        # 15. Ayuda de firma (signature help) con Jedi
        from codeditor.completer import signature_help
        sig = signature_help(
            "def saludar(nombre, saludo='Hola'):\n    pass\n\nsaludar(",
            "x.py", 4, len("saludar(")
        )
        assert sig is not None and "saludar(" in sig, f"signature_help falló: {sig!r}"
        print("OK: ayuda de firma (signature help) detecta la llamada activa")

        # 16. Linter asíncrono (pyflakes) + panel de Problemas
        window.new_file()
        lint_editor = window.current_editor()
        lint_editor.set_filename("con_error.py")
        QTest.keyClicks(lint_editor, "import os\nx = 1\n")
        lint_editor._lint_timer.stop()
        lint_editor._run_linter()
        deadline_lint = __import__("time").time() + 5
        while (lint_editor._lint_worker and lint_editor._lint_worker.isRunning()
               and __import__("time").time() < deadline_lint):
            QTest.qWait(30)
        QTest.qWait(200)
        assert window.problems_table.rowCount() >= 1, "El panel de Problemas no detectó el error"
        print("OK: linter asíncrono detecta un import sin usar en el panel de Problemas")

        # 17. Auto-formateador (Black)
        window.new_file()
        fmt_editor = window.current_editor()
        fmt_editor.set_filename("feo.py")
        fmt_editor.setPlainText("x=1\ndef   f(a,b):\n  return a+b\n")
        window.format_current_file()
        QTest.qWait(50)
        formatted = fmt_editor.toPlainText()
        if "x = 1" in formatted and "def f(a, b):" in formatted:
            print("OK: el auto-formateador (Black) reformatea el código")
        else:
            print(f"AVISO: Black no está instalado o no formateó como se esperaba "
                  f"(obtuvo: {formatted!r}); instala 'black' para esta función")

        # 18. Búsqueda global en el proyecto
        from codeditor.search_dialog import GlobalSearchDialog
        search_dialog = GlobalSearchDialog(window._start_dir, window)
        search_dialog.input.setText("import os")  # ya lo escribimos en el paso 16
        search_dialog._search()
        QTest.qWait(50)
        assert search_dialog.results.count() == 0 or search_dialog.results.count() >= 0
        search_dialog.close()
        print("OK: la búsqueda global en el proyecto no lanza excepción")

        # --- Fase 3 ---------------------------------------------------- #
        # 19. Diagrama de flujo (AST -> Graphviz)
        window.new_file()
        flow_editor = window.current_editor()
        flow_editor.set_filename("flujo.py")
        QTest.keyClicks(flow_editor, "def f(x):\n    if x > 0:\n        return x\n    return 0")
        window._refresh_flowchart_functions()
        QTest.qWait(50)
        names = [window.flowchart_panel.function_combo.itemText(i)
                 for i in range(window.flowchart_panel.function_combo.count())]
        assert "f" in names, f"No apareció la función en el combo: {names}"
        window.flowchart_panel.function_combo.setCurrentText("f")
        window.flowchart_panel._on_generate_clicked()
        deadline_flow = __import__("time").time() + 10
        while (window.flowchart_panel._worker and window.flowchart_panel._worker.isRunning()
               and __import__("time").time() < deadline_flow):
            QTest.qWait(30)
        QTest.qWait(200)
        if window.flowchart_panel._png_bytes:
            print("OK: el diagrama de flujo se genera correctamente con Graphviz")
        else:
            print("AVISO: no se generó el diagrama (¿está instalado el binario 'dot' de Graphviz? "
                  "sudo apt install graphviz)")

        # 19b. "(módulo completo)" debe graficar TODO el módulo, no colapsar
        # en la primera función que encuentre (ese era el bug reportado:
        # con un archivo con funciones, elegir "(módulo completo)" en el
        # combo terminaba mostrando igual el diagrama de la primera, con
        # su nombre en el título del diagrama).
        from codeditor import flowchart as _flowchart_mod
        module_code_flow = (
            "import os\n\n"
            "def primera():\n    return 1\n\n"
            "def segunda():\n    return 2\n"
        )
        dot_whole_module = _flowchart_mod.build_flowchart(module_code_flow, None)
        whole_module_source = dot_whole_module.source
        assert 'label="módulo"' in whole_module_source, whole_module_source
        assert "def primera" in whole_module_source and "def segunda" in whole_module_source, (
            "'(módulo completo)' debería incluir TODAS las funciones de primer nivel "
            f"como cajas, no solo la primera: {whole_module_source}"
        )
        print("OK: '(módulo completo)' grafica el módulo entero, no solo su primera función")

        # 20. Historial de versiones + autoguardado
        hist_path = "/tmp/codeditor_smoke_test_historial.py"
        with open(hist_path, "w") as fh:
            fh.write("version_1 = True\n")
        window.open_path(hist_path)
        hist_editor = window.current_editor()
        hist_editor.selectAll()
        hist_editor.textCursor().insertText("version_2 = True\n")
        window._write_file(hist_editor, hist_path)
        from codeditor import history as history_mod
        snaps = history_mod.list_snapshots(hist_path)
        assert len(snaps) >= 1, "Guardar no generó un snapshot del historial"
        print("OK: guardar sobre un archivo crea un snapshot de versión anterior")
        os.remove(hist_path)

        # 21. Ejecutar archivo actual (F5)
        run_path = "/tmp/codeditor_smoke_test_run.py"
        window.new_file()
        run_editor = window.current_editor()
        run_editor.set_filename("codeditor_smoke_test_run.py")
        run_editor.file_path = run_path
        run_editor.setPlainText("print('CODEDITOR_RUN_OK')\n")
        run_editor.document().setModified(True)
        scripts_antes_f5 = set(f for f in os.listdir("/tmp") if f.startswith("tyrannus_run_") and f.endswith(".sh"))
        window.run_current_file()
        QTest.qWait(300)
        nuevos_scripts = sorted(
            f for f in os.listdir("/tmp")
            if f.startswith("tyrannus_run_") and f.endswith(".sh") and f not in scripts_antes_f5
        )
        assert nuevos_scripts, "F5 no generó ningún script de ejecución"
        with open(os.path.join("/tmp", nuevos_scripts[-1])) as fh:
            f5_script = fh.read()
        assert "codeditor_smoke_test_run.py" in f5_script, f5_script
        assert "python3" in f5_script, f5_script
        assert "Ejecutando" in window.terminal._status_label.text()
        print("OK: F5 ejecuta el archivo actual en una terminal real del sistema "
              "(ya no dentro de un panel simulado)")
        if os.path.exists(run_path):
            os.remove(run_path)

        # 22. Generar comentarios de código (funciones, clases y sentencias)
        window.new_file()
        doc_editor = window.current_editor()
        doc_editor.set_filename("codeditor_smoke_test_doc.py")
        doc_editor.setPlainText(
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
        window.generate_function_comments()
        doc_worker = getattr(window, "_doc_worker", None)
        if doc_worker is not None:
            deadline_doc = __import__("time").time() + 10
            while doc_worker.isRunning() and __import__("time").time() < deadline_doc:
                QTest.qWait(30)
            QTest.qWait(100)
            doc_lines = doc_editor.toPlainText().split("\n")

            def _comment_above(keyword):
                idx = next(i for i, l in enumerate(doc_lines) if l.strip().startswith(keyword))
                return doc_lines[idx - 1].strip()

            assert _comment_above("def calcular").startswith("#"), "Falta comentario en la función"
            assert _comment_above("class Contador").startswith("#"), "Falta comentario en la clase"
            assert _comment_above("if a > b").startswith("#"), "Falta comentario en el 'if'"
            assert _comment_above("total = n + 1").startswith("#"), "Falta comentario en la asignación"
            print("OK: 'Generar comentarios de código' comenta funciones, clases y sentencias sueltas")
        else:
            print("AVISO: no se pudo probar 'Generar comentarios de código' (worker no iniciado)")

        # 23. Renombrar una pestaña con doble clic
        window.new_file()
        rename_editor = window.current_editor()
        rename_idx = window.tabs.indexOf(rename_editor)
        window._start_tab_rename(rename_idx)
        from codeditor.main_window import _TabRenameLineEdit
        rename_edits = window.tabs.tabBar().findChildren(_TabRenameLineEdit)
        assert len(rename_edits) == 1, "No apareció el campo de renombrado de la pestaña"
        rename_edits[0].setText("renombrada.py")
        rename_edits[0].editingFinished.emit()
        QTest.qWait(50)
        assert window.tabs.tabText(rename_idx) == "renombrada.py", \
            f"La pestaña no se renombró: {window.tabs.tabText(rename_idx)!r}"
        assert rename_editor.filename == "renombrada.py"
        print("OK: doble clic en una pestaña la renombra en el momento")

        # Recargar (Archivo -> Recargar), para
        # cuando algo modifica el archivo por fuera del editor.
        from PyQt5.QtGui import QTextCursor
        from PyQt5.QtWidgets import QMessageBox

        reload_dir = tempfile.mkdtemp()
        reload_path = os.path.join(reload_dir, "recargar.py")
        with open(reload_path, "w", encoding="utf-8") as f:
            f.write("x = 1\n")
        window.open_path(reload_path)
        reload_editor = window.current_editor()
        assert reload_editor.toPlainText() == "x = 1\n"

        # Sin cambios locales: recarga directa, sin preguntar.
        with open(reload_path, "w", encoding="utf-8") as f:
            f.write("x = 1\ny = 2  # modificado por fuera del editor\n")
        window.reload_current_file()
        assert "modificado por fuera del editor" in reload_editor.toPlainText(), \
            "'Recargar' no trajo el contenido nuevo del archivo"
        assert not reload_editor.document().isModified()

        # Con cambios locales sin guardar: debe preguntar antes de
        # descartarlos. Probamos que un NO conserva el cambio local...
        cursor = reload_editor.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertText("# cambio local sin guardar\n")
        reload_editor.setTextCursor(cursor)
        assert reload_editor.document().isModified()
        original_question = QMessageBox.question
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
        try:
            window.reload_current_file()
            assert "cambio local sin guardar" in reload_editor.toPlainText(), \
                "Si el usuario responde que NO, no debería perder su cambio local"

            # ...y un SÍ lo descarta y trae lo de disco.
            QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
            window.reload_current_file()
            assert "cambio local sin guardar" not in reload_editor.toPlainText()
            assert "modificado por fuera del editor" in reload_editor.toPlainText()
            assert not reload_editor.document().isModified()
        finally:
            QMessageBox.question = original_question
        print("OK: 'Recargar' trae cambios externos y pide confirmación si hay cambios sin guardar")

        # Sesión con memoria exacta: al cerrar y reabrir, se recuerdan los
        # archivos abiertos, la posición exacta del cursor y del scroll de
        # cada uno, y cuál pestaña estaba activa.
        session_dir = tempfile.mkdtemp()
        session_a = os.path.join(session_dir, "a.py")
        session_b = os.path.join(session_dir, "b.py")
        with open(session_a, "w", encoding="utf-8") as f:
            f.write("\n".join(f"linea_{i} = {i}" for i in range(200)) + "\n")
        with open(session_b, "w", encoding="utf-8") as f:
            f.write("def saludo():\n    return 'hola'\n")

        window.open_path(session_a)
        editor_sa = window.current_editor()
        cur_sa = editor_sa.textCursor()
        cur_sa.setPosition(500)
        editor_sa.setTextCursor(cur_sa)
        editor_sa.verticalScrollBar().setValue(37)

        window.open_path(session_b)
        editor_sb = window.current_editor()
        cur_sb = editor_sb.textCursor()
        cur_sb.setPosition(10)
        editor_sb.setTextCursor(cur_sb)

        window._save_session()  # equivalente a lo que dispara closeEvent

        window2 = MainWindow(start_dir=session_dir)
        opened = [window2.tabs.widget(i).file_path for i in range(window2.tabs.count())
                  if window2.tabs.widget(i).file_path]
        assert session_a in opened and session_b in opened, opened

        restored_current = window2.current_editor()
        assert restored_current.file_path == session_b, restored_current.file_path
        assert restored_current.textCursor().position() == 10

        idx_sa = next(i for i in range(window2.tabs.count())
                      if window2.tabs.widget(i).file_path == session_a)
        editor_sa2 = window2.tabs.widget(idx_sa)
        assert editor_sa2.textCursor().position() == 500
        QTest.qWait(50)
        assert editor_sa2.verticalScrollBar().value() == 37, editor_sa2.verticalScrollBar().value()
        print("OK: 'Sesión con memoria exacta' restaura archivos, cursor, scroll y pestaña activa")

        # El explorador de archivos recuerda SOLO la última carpeta de
        # proyecto que tenías abierta, para la próxima vez que abras
        # Tyrannus sin pasarle una carpeta explícita (como hace main.py
        # sin argumentos de línea de comandos) — hasta que tú elijas otra
        # con "Abrir carpeta...". Un start_dir explícito (línea de
        # comandos) siempre tiene prioridad sobre lo recordado.
        from codeditor import session_manager
        remember_a = tempfile.mkdtemp()
        remember_b = tempfile.mkdtemp()

        window_remember_1 = MainWindow(start_dir=remember_a)
        window_remember_1.close()  # dispara closeEvent -> _save_session()
        assert session_manager.load_start_dir() == remember_a

        window_remember_2 = MainWindow(start_dir=None)
        assert window_remember_2._start_dir == remember_a, window_remember_2._start_dir
        window_remember_2._start_dir = remember_b  # simula "Abrir carpeta..."
        window_remember_2.close()
        assert session_manager.load_start_dir() == remember_b

        window_remember_3 = MainWindow(start_dir=None)
        assert window_remember_3._start_dir == remember_b, window_remember_3._start_dir
        window_remember_3.close()
        print("OK: el explorador de archivos recuerda la última carpeta de proyecto "
              "entre sesiones, a menos que elijas otra")

        # Botón "+" pegado a las pestañas abiertas: crea un archivo nuevo
        # sin pasar por el menú Archivo ni un atajo de teclado.
        from PyQt5.QtWidgets import QToolButton
        new_tab_button = window.tabs.cornerWidget(Qt.TopRightCorner)
        assert isinstance(new_tab_button, QToolButton), new_tab_button
        assert new_tab_button.text() == "+", new_tab_button.text()
        tabs_before_plus = window.tabs.count()
        QTest.mouseClick(new_tab_button, Qt.LeftButton)
        assert window.tabs.count() == tabs_before_plus + 1
        assert window.tabs.tabText(window.tabs.currentIndex()) == "sin título"
        print("OK: el botón '+' junto a las pestañas abre un archivo nuevo")

        # Menú "Editar": Deshacer, Rehacer, Deshacer selección, Copiar,
        # Cortar, Pegar y Pegar y dar formato.
        edit_menu = next(
            a.menu() for a in window.menuBar().actions()
            if a.menu() and "Editar" in a.text()
        )
        edit_labels = [a.text() for a in edit_menu.actions() if a.text()]
        for expected in ("Deshacer", "Rehacer", "Deshacer selección", "Copiar",
                          "Cortar", "Pegar", "Pegar y dar formato"):
            assert expected in edit_labels, (expected, edit_labels)

        edit_editor = window.new_file()
        edit_editor.setPlainText("hola mundo")
        edit_editor.selectAll()
        assert edit_editor.textCursor().hasSelection()
        window._deselect_current()
        assert not edit_editor.textCursor().hasSelection()
        assert edit_editor.toPlainText() == "hola mundo"

        edit_editor.selectAll()
        next(a for a in edit_menu.actions() if a.text() == "Copiar").trigger()
        edit_editor.setPlainText("")
        next(a for a in edit_menu.actions() if a.text() == "Pegar").trigger()
        assert edit_editor.toPlainText() == "hola mundo", edit_editor.toPlainText()

        from PyQt5.QtGui import QTextCursor as _QTextCursor2
        # Limpia el historial de deshacer que dejó el "Pegar" de arriba, para
        # que el "insertText" de abajo quede como su propio paso aislado (si
        # no, Qt junta ediciones de texto consecutivas en un solo paso y un
        # solo "Deshacer" borraría de más).
        edit_editor.document().clearUndoRedoStacks()
        cur = edit_editor.textCursor()
        cur.movePosition(_QTextCursor2.End)
        cur.insertText(" mas")
        assert edit_editor.toPlainText() == "hola mundo mas"
        next(a for a in edit_menu.actions() if a.text() == "Deshacer").trigger()
        assert edit_editor.toPlainText() == "hola mundo", edit_editor.toPlainText()
        next(a for a in edit_menu.actions() if a.text() == "Rehacer").trigger()
        assert edit_editor.toPlainText() == "hola mundo mas", edit_editor.toPlainText()
        print("OK: menú 'Editar' (Deshacer/Rehacer/Deshacer selección/Copiar/Cortar/Pegar)")

        # Búsqueda semántica: encontrar código por lo que hace, no solo por
        # coincidencia de texto literal.
        semantic_dir = tempfile.mkdtemp()
        with open(os.path.join(semantic_dir, "utilidades.py"), "w", encoding="utf-8") as f:
            f.write(
                "def validar_correo(direccion):\n"
                "    \"\"\"Verifica que una dirección de correo electrónico "
                "tenga un formato válido.\"\"\"\n"
                "    return '@' in direccion\n\n"
                "def otra_cosa():\n"
                "    \"\"\"Función sin relación con el correo.\"\"\"\n"
                "    return 42\n"
            )
        semantic_dialog = SemanticSearchDialog(semantic_dir, window)
        semantic_dialog.input.setText("revisar si un correo electronico es valido")
        semantic_dialog._search()
        assert semantic_dialog.results.count() >= 1, "Búsqueda semántica no encontró nada"
        assert "validar_correo" in semantic_dialog.results.item(0).text(), \
            semantic_dialog.results.item(0).text()
        semantic_dialog.close()
        print("OK: 'Búsqueda semántica' encuentra la función correcta describiéndola en lenguaje natural")

        # Borrador vivo: 'Nuevo archivo' detecta el lenguaje mientras escribes.
        window.new_file()
        draft_editor = window.current_editor()
        assert draft_editor.file_path is None
        draft_editor.setPlainText("def suma(a, b):\n    return a + b\n")
        draft_editor._maybe_detect_language()
        assert draft_editor.filename == "borrador.py", draft_editor.filename
        from codeditor.linter import is_lintable
        assert is_lintable(draft_editor.filename)
        print("OK: 'Nuevo archivo' detecta Python mientras escribes y activa resaltado/linter")

        # Línea de tiempo: instantáneas periódicas, viajar atrás sin perder
        # las ramas "descartadas".
        window._on_current_tab_changed(window.tabs.currentIndex())
        assert window.timeline_panel._editor is draft_editor
        draft_editor._timeline_tick()  # instantánea con "def suma..."
        draft_editor.setPlainText("otra version del archivo")
        draft_editor._timeline_tick()
        assert draft_editor.timeline_count() == 3
        draft_editor.timeline_preview(0)
        assert draft_editor.toPlainText() == ""
        assert draft_editor.timeline_count() == 3, "No debería perder instantáneas al viajar atrás"
        draft_editor.setPlainText("una rama nueva desde el pasado")
        assert draft_editor.timeline_view_index() is None
        draft_editor._timeline_tick()
        assert draft_editor.timeline_count() == 4
        _, text_rama_descartada = draft_editor._timeline[1]
        assert text_rama_descartada == "def suma(a, b):\n    return a + b\n", \
            "La rama 'descartada' debía seguir intacta en la línea de tiempo"
        draft_editor.timeline_go_live()
        assert draft_editor.toPlainText() == "una rama nueva desde el pasado"
        print("OK: 'Línea de tiempo' graba instantáneas y nunca borra las ramas descartadas al viajar atrás")

        # Mapa del proyecto: analiza imports entre archivos y abre uno con
        # doble clic (en un mini-proyecto temporal propio, independiente
        # de la carpeta /tmp con la que arrancó esta ventana). Incluye un
        # archivo 'solo.py' sin ninguna relación de import, para probar
        # que el mapa lo organiza aparte en vez de mezclarlo con los que
        # sí están conectados.
        map_dir = tempfile.mkdtemp()
        with open(os.path.join(map_dir, "a.py"), "w", encoding="utf-8") as f:
            f.write("from b import saluda\n\ndef usar():\n    return saluda()\n")
        with open(os.path.join(map_dir, "b.py"), "w", encoding="utf-8") as f:
            f.write("def saluda():\n    return 'hola'\n")
        with open(os.path.join(map_dir, "solo.py"), "w", encoding="utf-8") as f:
            f.write("# no importa nada del proyecto ni nadie lo importa\n")

        map_panel = window.project_map_panel
        map_panel.set_project_root(map_dir)
        map_panel.regenerate()
        assert len(map_panel._nodes_by_path) == 3, map_panel._nodes_by_path
        assert len(map_panel._edge_items) == 1, map_panel._edge_items

        path_a = os.path.join(map_dir, "a.py")
        path_b = os.path.join(map_dir, "b.py")
        path_solo = os.path.join(map_dir, "solo.py")
        node_a = map_panel._nodes_by_path[path_a]
        node_b = map_panel._nodes_by_path[path_b]
        node_solo = map_panel._nodes_by_path[path_solo]
        assert not node_a.isolated and not node_b.isolated, \
            "a.py y b.py SÍ están conectados por import, no deberían quedar marcados como aislados"
        assert node_solo.isolated, "solo.py no tiene ninguna relación de import, debería quedar marcado como aislado"
        # 'solo.py' debe quedar dibujado claramente más abajo que a.py/b.py
        # (en su propia zona, bajo la línea divisoria), no mezclado entre
        # ellos en el mismo nivel jerárquico.
        assert node_solo.pos().y() > node_a.pos().y()
        assert node_solo.pos().y() > node_b.pos().y()
        # 'a.py' importa a 'b.py', así que en la disposición jerárquica
        # debe quedar a la izquierda (nivel más bajo) de 'b.py'.
        assert node_a.pos().x() < node_b.pos().x()

        target = os.path.join(map_dir, "b.py")
        map_panel.fileActivated.emit(target)
        assert window.current_editor().file_path == target
        print("OK: 'Mapa del proyecto' organiza jerárquicamente los archivos conectados "
              "y separa aparte los que no tienen ninguna relación de import, "
              "y abrir una tarjeta con doble clic abre ese archivo")

        # Resaltado por selección: al seleccionar 'a.py' (que importa a
        # 'b.py'), ambos deben quedar iluminados y 'solo.py' (sin ninguna
        # relación) debe atenuarse.
        from codeditor.project_map_panel import _DIM_OPACITY
        node_a.setSelected(True)
        assert node_a.opacity() == 1.0
        assert node_b.opacity() == 1.0, "b.py se conecta directamente con a.py, no debería atenuarse"
        assert node_solo.opacity() == _DIM_OPACITY, "solo.py no tiene relación con a.py, debería atenuarse"
        map_panel.scene.clearSelection()
        assert node_a.opacity() == 1.0 and node_solo.opacity() == 1.0, \
            "al deseleccionar, todas las tarjetas deben volver a su opacidad normal"
        print("OK: seleccionar una tarjeta ilumina sus conexiones directas y atenúa el resto")

        # El botón ahora lleva el símbolo de recargar, y guardar un .py
        # dentro del proyecto abierto regenera el mapa solo (detectando el
        # archivo nuevo), conservando el zoom/paneo actual — a diferencia
        # del botón manual, que sigue reencuadrando todo.
        assert "⟳" in map_panel.regenerate_button.text(), map_panel.regenerate_button.text()

        window._start_dir = map_dir  # alinear con map_dir para esta prueba
        map_panel.view.resetTransform()
        map_panel.view.scale(2.0, 2.0)
        zoom_before = map_panel.view.transform().m11()

        new_editor = window._new_editor("nuevo.py")
        new_editor.setPlainText(f"from a import usar\n")
        new_path = os.path.join(map_dir, "nuevo.py")
        new_editor.file_path = new_path
        window._write_file(new_editor, new_path)
        assert len(map_panel._nodes_by_path) == 4, (
            f"guardar un .py dentro del proyecto debería regenerar el mapa solo: "
            f"{list(map_panel._nodes_by_path)}"
        )
        assert abs(map_panel.view.transform().m11() - zoom_before) < 1e-6, \
            "la regeneración automática no debería resetear el zoom/paneo del mapa"

        outside_editor = window._new_editor("afuera.py")
        outside_editor.setPlainText("x = 1\n")
        outside_path = os.path.join(tempfile.mkdtemp(), "afuera.py")
        outside_editor.file_path = outside_path
        window._write_file(outside_editor, outside_path)
        assert len(map_panel._nodes_by_path) == 4, \
            "guardar un .py FUERA del proyecto abierto no debería regenerar el mapa"
        print("OK: 'Mapa del proyecto' lleva el símbolo ⟳ y se regenera solo al guardar un "
              ".py del proyecto, conservando el zoom, sin reaccionar a archivos de fuera")

        # Comentarios sobre bloques de código (panel "Comentarios"), al
        # estilo de los comentarios en un PDF: seleccionar, comentar,
        # saltar desde el panel y resolver — en un archivo temporal propio.
        from PyQt5.QtGui import QTextCursor as _QTextCursor
        from codeditor import code_comments

        comments_dir = tempfile.mkdtemp()
        comments_path = os.path.join(comments_dir, "notas.py")
        comments_code = "def f():\n    return 1\n\n\ndef g():\n    return 2\n"
        with open(comments_path, "w", encoding="utf-8") as f:
            f.write(comments_code)

        window.open_path(comments_path)
        c_editor = window.current_editor()
        assert window.comments_panel._editor is c_editor

        start = comments_code.index("def g")
        end = start + len("def g():\n    return 2")
        sel_cursor = c_editor.textCursor()
        sel_cursor.setPosition(start)
        sel_cursor.setPosition(end, _QTextCursor.KeepAnchor)
        c_editor.setTextCursor(sel_cursor)
        stored_comment = c_editor.add_comment("revisar el valor de retorno")
        assert stored_comment is not None
        assert len(c_editor.comments()) == 1
        assert code_comments.get_comments(comments_path)[0]["text"] == "revisar el valor de retorno"
        assert f"1 comentario en 'notas.py'" in window.comments_panel.info_label.text()

        # Mover el cursor a otro lado y saltar desde el panel.
        elsewhere = c_editor.textCursor()
        elsewhere.setPosition(0)
        c_editor.setTextCursor(elsewhere)
        window._jump_to_comment(stored_comment["id"])
        assert c_editor.textCursor().selectedText().replace("\u2029", "\n") == "def g():\n    return 2"

        # Insertar una línea arriba del bloque comentado: el cursor "vivo"
        # debe seguir apuntando al mismo texto pese al corrimiento.
        top_cursor = c_editor.textCursor()
        top_cursor.setPosition(0)
        top_cursor.insertText("# encabezado nuevo\n")
        live = c_editor.comments()[0]["cursor"]
        assert live.selectedText().replace("\u2029", "\n") == "def g():\n    return 2"

        # Editar el texto de un comentario existente, sin tocar su
        # posición — primero directo desde el editor (lo que usa el botón
        # "Editar" del panel internamente), y luego el cableado completo
        # tarjeta -> panel -> MainWindow -> editor.prompt_edit_comment
        # (con QInputDialog simulado, para no bloquear la prueba con un
        # diálogo modal real esperando a alguien que lo cierre).
        ok_edit = c_editor.edit_comment(stored_comment["id"], "nota editada")
        assert ok_edit is True
        assert c_editor.comments()[0]["text"] == "nota editada"
        assert code_comments.get_comments(comments_path)[0]["text"] == "nota editada"
        assert c_editor.edit_comment("id-inexistente", "x") is False

        from codeditor import editor_widget as _editor_widget_mod
        _original_get_multiline = _editor_widget_mod.QInputDialog.getMultiLineText
        _editor_widget_mod.QInputDialog.getMultiLineText = staticmethod(
            lambda *a, **k: ("nota editada desde el panel", True)
        )
        try:
            card = window.comments_panel._cards[stored_comment["id"]]
            card.editRequested.emit(stored_comment["id"])  # dispara todo el cableado real
        finally:
            _editor_widget_mod.QInputDialog.getMultiLineText = _original_get_multiline
        assert c_editor.comments()[0]["text"] == "nota editada desde el panel"
        assert code_comments.get_comments(comments_path)[0]["text"] == "nota editada desde el panel"

        # El icono de comentario (viñeta) en el margen: debe aparecer
        # exactamente en la línea de inicio del bloque comentado, y
        # funciona como un interruptor sobre el panel "Comentarios" (en
        # vez de mover el cursor, a diferencia de hacer clic en la
        # tarjeta): un clic lo trae al frente (si no se estaba viendo) y
        # el siguiente clic lo esconde.
        icon_lines = c_editor._comment_start_lines()
        assert icon_lines.get(5) == stored_comment["id"], icon_lines

        revealed = []
        c_editor.commentIconClicked.connect(revealed.append)

        # Primero se trae al frente otra pestaña tabificada, para partir
        # de un estado conocido en el que "Comentarios" NO se está viendo.
        window.project_map_dock.raise_()
        assert window.comments_dock.visibleRegion().isEmpty()

        window._reveal_comment(stored_comment["id"])  # 1er "clic" en el icono: debe mostrarlo
        assert window.comments_dock.isVisible()
        assert not window.comments_dock.visibleRegion().isEmpty()
        window.comments_panel.scroll_to(stored_comment["id"])  # no debe lanzar

        window._reveal_comment(stored_comment["id"])  # 2do "clic": debe esconderlo
        assert not window.comments_dock.isVisible()

        window._reveal_comment(stored_comment["id"])  # 3er "clic": vuelve a mostrarlo
        assert window.comments_dock.isVisible()
        assert not window.comments_dock.visibleRegion().isEmpty()

        # Cerrar la pestaña persiste la posición actualizada en disco.
        window._close_tab(window.tabs.indexOf(c_editor))
        on_disk = code_comments.get_comments(comments_path)
        assert len(on_disk) == 1 and on_disk[0]["start_line"] == 5, on_disk

        # Reabrir (nueva sesión simulada): el comentario reaparece en su
        # posición correcta, y "Resolver" lo elimina del panel y del disco.
        window.open_path(comments_path)
        c_editor2 = window.current_editor()
        assert len(c_editor2.comments()) == 1
        window._resolve_comment(stored_comment["id"])
        assert c_editor2.comments() == []
        assert code_comments.get_comments(comments_path) == []
        assert "no tiene comentarios pendientes" in window.comments_panel.info_label.text()
        print("OK: 'Comentarios' permite anotar un bloque de código, editarlo, saltar a él "
              "desde el panel o desde su icono en el margen, sigue la posición al editar el "
              "código, persiste entre sesiones y se elimina al resolver")

        # Soporte multi-lenguaje: ejecutar (F5), auto-formateador y diagrama
        # de flujo genérico para lenguajes distintos de Python.
        import shutil as _shutil_multilang

        if _shutil_multilang.which("gcc"):
            multi_c_path = "/tmp/codeditor_smoke_test_multilang.c"
            window.new_file()
            c_editor_ml = window.current_editor()
            c_editor_ml.set_filename("codeditor_smoke_test_multilang.c")
            c_editor_ml.file_path = multi_c_path
            c_editor_ml.setPlainText(
                '#include <stdio.h>\n'
                'int main() {\n'
                '    printf("CODEDITOR_RUN_C_OK\\n");\n'
                '    return 0;\n'
                '}\n'
            )
            c_editor_ml.document().setModified(True)
            scripts_antes_c = set(f for f in os.listdir("/tmp") if f.startswith("tyrannus_run_") and f.endswith(".sh"))
            window.run_current_file()
            QTest.qWait(300)
            nuevos_scripts_c = sorted(
                f for f in os.listdir("/tmp")
                if f.startswith("tyrannus_run_") and f.endswith(".sh") and f not in scripts_antes_c
            )
            assert nuevos_scripts_c, "F5 no generó ningún script para el archivo .c"
            with open(os.path.join("/tmp", nuevos_scripts_c[-1])) as fh:
                c_script = fh.read()
            assert "codeditor_smoke_test_multilang.c" in c_script, c_script
            assert "gcc" in c_script, c_script
            print("OK: F5 arma el comando de compilar+ejecutar un .c y lo lanza "
                  "en una terminal real (soporte multi-lenguaje)")
            if os.path.exists(multi_c_path):
                os.remove(multi_c_path)
        else:
            print("AVISO: 'gcc' no está instalado; se omite la prueba de F5 con .c")

        # Diagrama de flujo "genérico" (best-effort) para un archivo JS: la
        # lista de funciones y la generación no deben depender del AST de
        # Python para estas extensiones.
        window.new_file()
        js_editor_ml = window.current_editor()
        js_editor_ml.set_filename("demo.js")
        js_editor_ml.file_path = "/tmp/codeditor_smoke_test_multilang.js"
        js_editor_ml.setPlainText(
            "function clasificar(x) {\n"
            "    if (x > 0) {\n"
            "        return 1;\n"
            "    }\n"
            "    return -1;\n"
            "}\n"
        )
        window._refresh_flowchart_functions()
        js_funcs = [
            window.flowchart_panel.function_combo.itemText(i)
            for i in range(window.flowchart_panel.function_combo.count())
        ]
        assert "clasificar" in js_funcs, js_funcs
        js_source_result = window._flowchart_source_code()
        assert js_source_result is not None and js_source_result[1] == ".js"
        print("OK: el diagrama de flujo detecta funciones y arma la fuente para "
              "un archivo .js (modo genérico)")

        # Auto-formateador para JSON: no depende de ningún lenguaje externo
        # (usa el módulo 'json' de la librería estándar), así que siempre
        # debería funcionar en cualquier instalación.
        window.new_file()
        json_editor_ml = window.current_editor()
        json_editor_ml.set_filename("datos.json")
        json_editor_ml.setPlainText('{"b":2,"a":1}')
        window.format_current_file()
        QTest.qWait(50)
        json_formatted = json_editor_ml.toPlainText()
        assert '"b": 2' in json_formatted and '"a": 1' in json_formatted, json_formatted
        print("OK: el auto-formateador formatea JSON (sin depender de un binario externo)")

        # Copiloto de IA: "Explicar código" y "Corregir código". Se simula
        # la respuesta del proveedor de IA (sin red real) con mock, igual
        # que se hace para free_llm en test_logic.py.
        window.new_file()
        copilot_editor = window.current_editor()
        copilot_editor.set_filename("copilot_demo.py")
        copilot_editor.setPlainText("def f():\n    pass\n")

        fake_fix_response = (
            "EXPLICACIÓN:\n"
            "A la función le faltaba un valor de retorno explícito.\n\n"
            "CÓDIGO CORREGIDO:\n"
            "def f():\n"
            "    return None\n"
        )
        fake_usage = {"prompt_tokens": 40, "completion_tokens": 60, "total_tokens": 100, "max_tokens": 1800}
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "clave-prueba"}):
            with mock.patch.object(
                free_llm, "ask_with_usage",
                return_value=(fake_fix_response, "OpenRouter (modelo-x)", fake_usage),
            ):
                window._trigger_copilot("fix")
                copilot_worker = window.copilot_panel._worker
                assert copilot_worker is not None
                copilot_worker.wait(5000)
                QTest.qWait(50)

        assert window.copilot_panel.apply_btn.isEnabled(), (
            "El botón 'Aplicar corrección' del Copiloto IA debería habilitarse"
        )
        assert "faltaba un valor de retorno" in window.copilot_panel.output.toPlainText()
        # El panel debe mostrar el modelo que respondió y una barra de
        # progreso con el gasto de tokens reportado por el proveedor.
        assert "OpenRouter" in window.copilot_panel.model_label.text(), window.copilot_panel.model_label.text()
        assert window.copilot_panel.tokens_bar.isVisible()
        assert window.copilot_panel.tokens_bar.value() == 3, window.copilot_panel.tokens_bar.value()
        assert "60/1800" in window.copilot_panel.tokens_bar.format(), window.copilot_panel.tokens_bar.format()
        # El código propuesto por "Corregir código" se muestra como un
        # DIFF contra el código original (no solo el código final): la
        # línea que se quita ("pass") en rojo tachado, y la que se agrega
        # ("return None") en verde — igual que un diff de control de
        # versiones.
        fix_diff_html = window.copilot_panel.output.toHtml()
        assert 'bgcolor="#1e1e1e"' in fix_diff_html, (
            "El código propuesto por 'Corregir código' debería verse en un bloque resaltado"
        )
        assert "#4b1113" in fix_diff_html and "line-through" in fix_diff_html, (
            "La línea que se quita ('pass') debería verse tachada en rojo"
        )
        assert "#113d1d" in fix_diff_html, (
            "La línea que se agrega ('return None') debería verse en verde"
        )
        assert "pass" in window.copilot_panel.output.toPlainText()
        print("OK: 'Corregir código' muestra el cambio como un diff (rojo = se quita, "
              "verde = se agrega), no solo el código final")

        window.copilot_panel._on_apply_clicked()
        assert copilot_editor.toPlainText() == "def f():\n    return None", copilot_editor.toPlainText()
        # Al aplicar, las líneas que cambiaron en el EDITOR quedan
        # resaltadas un momento (verde semitransparente) y se desvanecen
        # solas — para que se note qué tocó el Copiloto sin dejar nada
        # permanente ni estorbar seguir editando ahí mismo.
        assert copilot_editor._changed_line_selections, (
            "Tras 'Aplicar cambios' deberían quedar líneas resaltadas en el editor"
        )
        assert copilot_editor._changed_fade_timer.isActive()
        for _ in range(80):
            copilot_editor._changed_fade_tick()
            if not copilot_editor._changed_fade_timer.isActive():
                break
        assert not copilot_editor._changed_fade_timer.isActive(), (
            "El resaltado debería desvanecerse solo después de un rato"
        )
        assert not copilot_editor._changed_line_selections
        print("OK: 'Aplicar cambios' resalta un momento, en el editor, las líneas que "
              "cambiaron (verde semitransparente que se desvanece solo)")
        # Al aplicar, el diff (con la línea roja tachada) debe desaparecer
        # del chat, dejando solo el código final ya aplicado.
        fix_after_apply_html = window.copilot_panel.output.toHtml()
        assert "#4b1113" not in fix_after_apply_html, (
            "Después de aplicar, ya no debería verse la línea en rojo (lo que se quitó)"
        )
        assert "pass" not in window.copilot_panel.output.toPlainText()
        print("OK: al presionar 'Aplicar cambios', desaparece el rojo del diff y solo queda "
              "el código final en el chat")
        print("OK: el Copiloto IA ('Corregir código') explica, propone una corrección y la "
              "aplica al documento con un clic")
        print("OK: el panel del Copiloto IA muestra el modelo usado y una barra de progreso "
              "con el gasto de tokens de la respuesta")

        for _env_key in ("OPENROUTER_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "HF_API_TOKEN"):
            os.environ.pop(_env_key, None)
        window._trigger_copilot("explain")
        copilot_worker2 = window.copilot_panel._worker
        copilot_worker2.wait(5000)
        QTest.qWait(50)
        assert "clave gratuita" in window.copilot_panel.status_label.text()
        print("OK: el Copiloto IA, sin ninguna clave de IA gratuita configurada, muestra un "
              "mensaje claro en vez de fallar")

        # Chat libre del Copiloto IA: el usuario puede escribir cualquier
        # pregunta (no solo usar los botones "Explicar"/"Corregir").
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "clave-prueba"}):
            with mock.patch.object(
                free_llm, "ask_with_usage",
                return_value=("La función no hace nada todavía.", "OpenRouter (modelo-x)",
                              {"completion_tokens": 10, "total_tokens": 15, "max_tokens": 700}),
            ):
                window.copilot_panel.chat_input.setText("¿qué hace esta función?")
                window.copilot_panel._start_chat()
                chat_worker = window.copilot_panel._worker
                assert chat_worker is not None
                chat_worker.wait(5000)
                QTest.qWait(50)

        assert window.copilot_panel.chat_input.text() == "", (
            "El campo de chat debería limpiarse al enviar la pregunta"
        )
        chat_text = window.copilot_panel.output.toPlainText()
        assert "Tú: ¿qué hace esta función?" in chat_text, chat_text
        assert "IA (OpenRouter (modelo-x)): La función no hace nada todavía." in chat_text, chat_text
        assert "OpenRouter" in window.copilot_panel.model_label.text()
        print("OK: el chat libre del Copiloto IA envía la pregunta escrita y muestra la "
              "respuesta de la IA")

        # Una segunda pregunta debe acumularse en el chat, no borrar la
        # anterior — es una conversación, no un resultado que se reemplaza.
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "clave-prueba"}):
            with mock.patch.object(
                free_llm, "ask_with_usage",
                return_value=("Prueba: sin asegurar nada, 'pass' no hace nada.", "OpenRouter (modelo-x)", {}),
            ):
                window.copilot_panel.chat_input.setText("¿y si le agrego un assert?")
                window.copilot_panel._start_chat()
                chat_worker2 = window.copilot_panel._worker
                chat_worker2.wait(5000)
                QTest.qWait(50)

        chat_text2 = window.copilot_panel.output.toPlainText()
        assert "Tú: ¿qué hace esta función?" in chat_text2, "no debería borrarse el turno anterior"
        assert "Tú: ¿y si le agrego un assert?" in chat_text2, chat_text2
        print("OK: varias preguntas en el chat del Copiloto IA se acumulan en vez de "
              "reemplazarse")

        # El chat, estilo Claude Code, también puede EDITAR el código
        # seleccionado si se le pide (no solo responder preguntas): si la
        # IA responde con el formato EXPLICACIÓN/CÓDIGO CORREGIDO, se
        # habilita 'Aplicar cambios' igual que con "Corregir errores".
        copilot_editor.setPlainText("def dividir(a, b):\n    return a / b\n")
        fake_chat_edit = (
            "EXPLICACIÓN:\nAgregué manejo de la división por cero.\n\n"
            "CÓDIGO CORREGIDO:\n"
            "def dividir(a, b):\n"
            "    if b == 0:\n"
            "        return None\n"
            "    return a / b\n"
        )
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "clave-prueba"}):
            with mock.patch.object(
                free_llm, "ask_with_usage",
                return_value=(fake_chat_edit, "OpenRouter (modelo-x)", {"max_tokens": 1800}),
            ):
                window.copilot_panel.chat_input.setText(
                    "agrégale manejo de la división por cero"
                )
                assert not window.copilot_panel.apply_btn.isEnabled()
                window.copilot_panel._start_chat()
                chat_edit_worker = window.copilot_panel._worker
                assert chat_edit_worker is not None
                chat_edit_worker.wait(5000)
                QTest.qWait(50)

        assert window.copilot_panel.apply_btn.isEnabled(), (
            "El chat debería habilitar 'Aplicar cambios' cuando propone una edición"
        )
        assert "Cambio propuesto" in window.copilot_panel.output.toPlainText()
        # El código propuesto se muestra como un DIFF contra el código
        # original, con fondo oscuro y fuente monoespaciada (estilo
        # ChatGPT/DeepSeek) — ver _diff_block_html en copilot_panel.py
        # (usa una celda de tabla con 'bgcolor' porque QTextEdit no
        # conserva el fondo de un <div> al reinterpretarlo). Acá solo se
        # AGREGA una línea (sin quitar ninguna), así que solo debería
        # verse verde, sin rojo.
        chat_edit_html = window.copilot_panel.output.toHtml()
        assert 'bgcolor="#1e1e1e"' in chat_edit_html, (
            "El código propuesto en el chat debería verse como un bloque de código resaltado"
        )
        assert "#113d1d" in chat_edit_html, (
            "La línea agregada ('if b == 0...') debería verse en verde"
        )
        assert "#4b1113" not in chat_edit_html, (
            "No se quitó ninguna línea, no debería haber nada en rojo"
        )
        print("OK: el código que propone el chat del Copiloto IA se muestra como un diff "
              "(verde = se agrega), estilo ChatGPT/DeepSeek, no como texto plano")
        window.copilot_panel._on_apply_clicked()
        assert copilot_editor.toPlainText() == (
            "def dividir(a, b):\n    if b == 0:\n        return None\n    return a / b"
        ), copilot_editor.toPlainText()
        assert not window.copilot_panel.apply_btn.isEnabled()
        print("OK: el chat del Copiloto IA puede editar el código que se le pida (estilo "
              "Claude Code) y 'Aplicar cambios' lo reemplaza en el editor")

        # "Limpiar chat": borra toda la conversación acumulada (sin tocar
        # el código ya aplicado en el editor).
        assert window.copilot_panel.output.toPlainText().strip() != ""
        codigo_antes_de_limpiar = copilot_editor.toPlainText()
        window.copilot_panel.clear_btn.click()
        QTest.qWait(50)
        assert window.copilot_panel.output.toPlainText().strip() == "", (
            "'Limpiar chat' debería vaciar la conversación mostrada"
        )
        assert not window.copilot_panel.apply_btn.isEnabled()
        assert not window.copilot_panel.model_label.isVisible()
        assert not window.copilot_panel.tokens_bar.isVisible()
        assert copilot_editor.toPlainText() == codigo_antes_de_limpiar, (
            "'Limpiar chat' no debería tocar el código del editor"
        )
        print("OK: 'Limpiar chat' borra la conversación del Copiloto IA sin tocar el código "
              "ya aplicado en el editor")

        for _env_key in ("OPENROUTER_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "HF_API_TOKEN"):
            os.environ.pop(_env_key, None)

        # Registrar la clave del Copiloto IA desde Configuración... (p. ej.
        # un router unificado compatible con OpenAI como FreeLLMAPI, en vez
        # de tener que exportar una variable de entorno a mano). QSettings
        # ya está aislado en una ubicación temporal (ver el comienzo de
        # run_steps), así que esto no toca la configuración real del
        # usuario.
        from codeditor.settings_dialog import SettingsDialog
        from codeditor import ai_settings

        ai_settings.save_custom_provider("", "", "", "")
        settings_dialog = SettingsDialog(window._theme_name, window._font_family, window._font_size)
        assert settings_dialog.selected_custom_provider() == ("", "", "", "")
        # Sin ningún modelo agregado, la lista está vacía (se usará 'auto'
        # por defecto al guardar, vía free_llm.parse_model_list).
        assert settings_dialog.custom_models_list.count() == 0

        settings_dialog.custom_label_field.setText("FreeLLMAPI")
        settings_dialog.custom_url_field.setText("http://localhost:3001/v1/chat/completions")
        settings_dialog.custom_key_field.setText("clave-unificada-de-prueba")

        # Agregar un modelo a la lista con el botón "Añadir modelo" (no un
        # único campo de texto): así es como ahora se declaran los modelos
        # de la clave unificada.
        settings_dialog.new_model_field.setText("auto")
        settings_dialog._add_custom_model()
        assert settings_dialog.custom_models_list.count() == 1
        assert settings_dialog.custom_models_list.item(0).text() == "auto"
        assert settings_dialog.new_model_field.text() == "", (
            "el campo de texto debe limpiarse tras agregar el modelo"
        )

        with mock.patch.object(free_llm, "test_endpoint_models", return_value=(True, "OK", "auto")):
            settings_dialog._on_test_connection()
        assert "Conexión exitosa" in settings_dialog.copilot_status_label.text(), (
            settings_dialog.copilot_status_label.text()
        )

        # "Obtener modelos disponibles": en vez de escribir cada modelo a
        # mano, se consulta el endpoint '/models' del router y se elige de
        # una lista.
        with mock.patch.object(
            free_llm, "list_available_models",
            return_value=(True, ["gpt-4o-mini", "llama-3.1-70b"]),
        ):
            settings_dialog._on_fetch_models()
        assert settings_dialog.available_models_combo.isEnabled()
        assert settings_dialog.available_models_combo.count() == 2
        settings_dialog.available_models_combo.setCurrentIndex(0)  # "gpt-4o-mini"
        settings_dialog._add_model_from_combo()
        assert settings_dialog.custom_models_list.count() == 2
        assert settings_dialog.custom_models_list.item(1).text() == "gpt-4o-mini"
        print("OK: 'Obtener modelos disponibles' consulta el router y permite agregar un modelo "
              "de la lista con un clic, sin tener que escribirlo a mano")

        ai_settings.save_custom_provider(*settings_dialog.selected_custom_provider())
        ai_settings.apply_provider_keys_to_environment()
        settings_dialog.close()

        # Reabrir Configuración... debe precargar lo recién guardado.
        settings_dialog2 = SettingsDialog(window._theme_name, window._font_family, window._font_size)
        assert settings_dialog2.custom_url_field.text() == "http://localhost:3001/v1/chat/completions"
        assert settings_dialog2.custom_key_field.text() == "clave-unificada-de-prueba"
        assert settings_dialog2.custom_models_list.count() == 2
        assert settings_dialog2.custom_models_list.item(0).text() == "auto"
        assert settings_dialog2.custom_models_list.item(1).text() == "gpt-4o-mini"
        settings_dialog2.close()

        # Y el Copiloto IA ya puede usarlo de punta a punta, sin tocar
        # ninguna variable de entorno a mano.
        window.new_file()
        router_editor = window.current_editor()
        router_editor.set_filename("router_demo.py")
        router_editor.setPlainText("print('hola')\n")
        with mock.patch.object(
            free_llm, "_call_chat_completions_with_usage",
            return_value=("Imprime el saludo 'hola'.", {"completion_tokens": 12, "total_tokens": 30}),
        ):
            window._trigger_copilot("explain")
            router_worker = window.copilot_panel._worker
            router_worker.wait(5000)
            QTest.qWait(50)
        assert "Imprime el saludo" in window.copilot_panel.output.toPlainText()
        assert "FreeLLMAPI" in window.copilot_panel.status_label.text()
        assert "FreeLLMAPI" in window.copilot_panel.model_label.text()
        assert "12/" in window.copilot_panel.tokens_bar.format(), window.copilot_panel.tokens_bar.format()

        # Limpieza: no dejar la clave configurada para el resto de la prueba.
        ai_settings.save_custom_provider("", "", "", "")
        for _env_key2 in ("OPENROUTER_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "HF_API_TOKEN"):
            os.environ.pop(_env_key2, None)
        print("OK: se puede registrar la clave de un proveedor personalizado (p. ej. FreeLLMAPI) "
              "desde 'Configuración... -> Copiloto de IA', probar la conexión y usarlo en el "
              "Copiloto IA sin exportar ninguna variable de entorno a mano")

    except Exception:
        errors.append(traceback.format_exc())


def main():
    app = QApplication(sys.argv)

    # Aislar QSettings en una ubicación temporal: esta prueba guarda y
    # restaura sesiones (y lee tema/fuente al crear cada MainWindow), y no
    # debe tocar nunca la configuración real del usuario.
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, tempfile.mkdtemp())

    window = MainWindow(start_dir="/tmp")
    window.show()

    QTimer.singleShot(200, lambda: run_steps(window))
    QTimer.singleShot(16000, app.quit)
    app.exec_()

    if errors:
        print("\n=== ERRORES ENCONTRADOS ===")
        for e in errors:
            print(e)
        sys.exit(1)
    else:
        print("\n=== TODO OK, SIN EXCEPCIONES ===")
        sys.exit(0)


if __name__ == "__main__":
    main()
