# Tyrannus Code Editor

<p align="center">
  <img src="codeditor/assets/logo_full.png" alt="Tyrannus" width="400">
</p>

Editor de código propio, estilo Sublime Text, hecho en Python + PyQt5.

## Características

- Barra de herramientas con botones **▶ Ejecutar** y **💾 Guardar** para
  el archivo actual (equivalen a F5 y Ctrl+S, que también se pueden
  seguir usando).
- Pestañas múltiples, explorador de archivos lateral, tema oscuro.
- **Al abrir, no se activan todos los paneles a la vez**: por defecto solo
  quedan al frente el **Explorador**, el **Copiloto IA** y la **Terminal**.
  Los demás paneles (Problemas, Diagrama de flujo, Línea de tiempo, Mapa
  del proyecto, Lenguaje natural → comando, Comentarios) siguen ahí,
  disponibles como pestaña (apilados junto a los anteriores, o desde
  `Ver →`), para que los selecciones tú cuando de verdad los necesites —
  no se cierran ni se eliminan, solo no aparecen activados de entrada.
- Resaltado de sintaxis multi-lenguaje (Python, JavaScript, HTML, CSS, Bash,
  Rust y más, vía Pygments) detectado automáticamente por extensión.
- Autocompletado:
  - **Python**: inteligente de verdad, usando [Jedi](https://jedi.readthedocs.io)
    (conoce tus variables, funciones, clases e imports reales).
  - **Otros lenguajes** (JavaScript, TypeScript, HTML, CSS, Bash, Rust, C,
    C++, Java, Go, PHP, Ruby, SQL y más): palabras clave propias de cada
    lenguaje (TypeScript tiene su propia lista, con `interface`, `type`,
    `enum`, etc., en vez de reusar la de JavaScript) + identificadores ya
    usados en el archivo abierto.
  - Se activa automáticamente tras 2+ letras, o a la fuerza con `Ctrl+Espacio`.
- Autoindentado: al presionar Enter después de una línea que abre un
  bloque (termina en `:` o en `{`), la línea siguiente ya arranca con una
  sangría de más — y mantiene la del bloque actual en cualquier otro
  caso. Funciona igual aunque la línea tenga paréntesis sin cerrar (p. ej.
  `def f():`), gracias al autocierre "inteligente": si escribís `(` se
  autocompleta el `)` de cierre, pero al escribir vos mismo ese `)` (o un
  `]`, `}` o comilla de cierre) justo encima del que ya estaba, el editor
  salta sobre él en vez de duplicarlo.
- Terminal (columna derecha, apilada debajo del Copiloto IA — ya no ocupa
  una franja de ancho completo abajo de todo, así el editor de código
  tiene casi toda la altura de la ventana): **no simula su propia
  terminal** dentro del editor — eso no podía ejecutar programas
  **interactivos** como `claude`
  (Claude Code), `vim`, `htop` o un `ssh` con prompts, porque no es una
  pseudo-terminal de verdad. En su lugar, el panel abre siempre una
  terminal **real** de tu sistema:
  - Un botón grande **"Abrir terminal del sistema"** la abre ya parada en
    la carpeta donde estás trabajando (prueba `x-terminal-emulator`,
    `mate-terminal`, `gnome-terminal`, `xfce4-terminal`, `konsole`,
    `tilix` y `xterm`, en ese orden, usando la primera que encuentre
    instalada). Esa carpeta se actualiza sola: es la del archivo de la
    pestaña activa (si ya está guardado en disco), o si no, la de la
    carpeta de proyecto abierta con "Abrir carpeta...". Dónde aparece la
    ventana en la pantalla (posición y tamaño) lo decide tu gestor de
    ventanas, igual que con cualquier otra terminal que abras en tu
    escritorio.
  - **"Ejecutar archivo actual" (`F5`)** también abre una terminal real
    (en vez de mostrar la salida dentro de un panel de Tyrannus) y corre
    ahí el comando, dejando la terminal abierta después — así funciona
    igual de bien con un programa que pida algo por teclado (`input()`)
    que con uno normal.
- Panel "Lenguaje natural → comando" (panel derecho):
  - Escribe una instrucción en español ("busca el archivo llamado notas.txt",
    "muestra el espacio en disco", "instala nmap"...) y te sugiere el comando
    bash equivalente.
  - **"Copiar comando"** lo copia al portapapeles (no se auto-ejecuta: una
    traducción por reglas o IA puede equivocarse, así que lo revisás antes
    de pegarlo vos mismo con `Ctrl+Shift+V`), y **"Abrir terminal del
    sistema"** te abre, ahí mismo, una terminal real donde pegarlo.
  - Funciona sin internet con un conjunto de reglas offline para los casos
    más comunes de administración Linux.
  - Si configuras la clave de alguno de los proveedores de IA **gratuitos**
    (ver "IA gratuita" más abajo), usa un modelo real para traducir cualquier
    instrucción con mucha más flexibilidad, con las reglas offline como
    respaldo si falla o no hay clave configurada.

### Fase 1: hacia un IDE completo

- **Temas y tipografía** (`Preferencias → Configuración...`):
  - **8 temas**: Oscuro (Monokai), Claro, Alto contraste, Dracula, Nord, One
    Dark, Solarized Light y Gruvbox Dark, aplicados en caliente a todo
    (editor, resaltado de sintaxis, terminal, pestañas, menús).
  - Selector de fuente monoespaciada, con prioridad a fuentes con ligaduras
    si las tienes instaladas (Fira Code, JetBrains Mono, Cascadia Code,
    Victor Mono) y tamaño ajustable.
  - **Vista previa en vivo**: el propio diálogo de Preferencias muestra un
    fragmento de código de ejemplo (con palabras clave, cadenas, números,
    comentarios, una clase y una función) resaltado con el tema, la fuente y
    el tamaño que vayas eligiendo — se actualiza al instante con cada
    cambio, sin necesidad de presionar Aceptar, así puedes probar varias
    combinaciones antes de decidir.
  - Tus preferencias se guardan automáticamente y se recuerdan la próxima vez.
- **Explorador de proyecto mejorado**:
  - `Archivo → Nuevo archivo en el proyecto...` (`Ctrl+Alt+N`): crea un
    archivo nuevo directo dentro de la carpeta abierta, sin diálogos extra.
  - Renombrado en línea: haz clic en un archivo del explorador y presiona
    `F2` (o doble clic lento) para renombrarlo; si tenías ese archivo
    abierto en una pestaña, se actualiza solo.
  - **Recuerda la carpeta entre sesiones**: al volver a abrir Tyrannus
    (sin pasarle una carpeta por línea de comandos), el explorador se
    queda en la última carpeta de proyecto que tenías abierta — no en el
    directorio desde el que se lanzó el programa — hasta que tú elijas
    otra con `Archivo → Abrir carpeta...`.
- **Pestañas y barra de estado**:
  - Botón **`+`** pegado a la derecha de las pestañas abiertas: crea un
    archivo nuevo "sin título" con un solo clic, sin tener que ir al menú
    `Archivo` ni usar `Ctrl+N`.
  - Las pestañas muestran un punto `•` cuando hay cambios sin guardar.
  - **Doble clic sobre una pestaña** para renombrarla en el momento: aparece
    un cuadro de texto justo encima, listo para escribir (`Escape` cancela
    sin aplicar nada). Si el archivo ya estaba guardado en disco, lo
    renombra de verdad (igual que el `F2` del explorador); si era una
    pestaña "sin título" todavía no guardada, solo cambia su nombre en
    memoria (y con eso el resaltado de sintaxis), sin forzar ningún diálogo
    de guardado.
  - La barra de estado (abajo) muestra el lenguaje detectado del archivo
    activo y la posición del cursor (línea y columna).
- **Menú "Editar"**: además de deshacer/rehacer y copiar/cortar/pegar de
  toda la vida, incluye:
  - **Deshacer** (`Ctrl+Z`) / **Rehacer** (`Ctrl+Shift+Z` o `Ctrl+Y`).
  - **Deshacer selección**: quita la selección de texto actual (el cursor
    se queda donde estaba) sin borrar ni cambiar nada del contenido.
  - **Copiar** (`Ctrl+C`), **Cortar** (`Ctrl+X`), **Pegar** (`Ctrl+V`) y
    **Pegar y dar formato** (`Ctrl+Shift+V`) — aquí hacen lo mismo que
    "Pegar", porque todo el texto del editor ya es texto plano (sin
    negrita, colores, etc.), así que no hay ningún formato que conservar
    o descartar.
- **Tomado de otros editores (VSCode / Sublime Text)**:
  - **Paleta de comandos** (`Ctrl+Shift+P`): busca y ejecuta cualquier
    acción del editor escribiendo parte de su nombre (búsqueda difusa, no
    hace falta escribirlo completo ni en orden exacto).
  - **Ir a archivo / "Goto Anything"** (`Ctrl+P`): busca y abre cualquier
    archivo del proyecto actual escribiendo parte de su nombre o ruta.
  - **Seleccionar siguiente ocurrencia** (`Ctrl+D`): selecciona la palabra
    bajo el cursor, y cada `Ctrl+D` adicional salta a la siguiente
    aparición de esa misma palabra en el documento — útil para revisar o
    renombrar ocurrencias una por una. (Nota: es selección-y-salto
    secuencial, no multi-cursor simultáneo como en VSCode/Sublime; eso
    queda como posible mejora futura por la complejidad de implementarlo
    bien sobre el widget de texto base de Qt.)

### Fase 2: hacia un IDE completo (editor, errores y productividad)

- **Snippets con tab-stops**: escribe un disparador y presiona `Tab` para
  expandirlo en una plantilla; cada `Tab` adicional salta al siguiente
  campo editable (como en VSCode/Sublime). Disponibles para Python
  (`for`, `while`, `def`, `class`, `try`, `ifmain`/`main`), JavaScript
  (`for`, `func`, `if`, `arrow`), HTML (`html5`), CSS (`media`), Bash
  (`for`, `if`, `func`) y Rust (`fn`, `for`). `Escape` cancela el modo
  snippet en cualquier momento.
- **Ayuda de firma (signature help)**: al escribir `(` o `,` dentro de una
  llamada a función en Python, aparece un globo con la firma completa de
  la función y el parámetro activo resaltado entre corchetes (usa Jedi,
  el mismo motor del autocompletado).
- **Linter asíncrono con panel de Problemas**: mientras escribes Python,
  un hilo en segundo plano (no bloquea la interfaz) analiza el código con
  [pyflakes](https://pypi.org/project/pyflakes/) y:
  - subraya en rojo ondulado las líneas con errores o advertencias;
  - las lista en el panel inferior **"Problemas"**, con archivo, línea y
    mensaje — doble clic en una fila salta directo a esa línea.
- **Auto-formateador** (`Ctrl+Alt+F` o `Código → Formatear documento`):
  reformatea el archivo activo de forma consistente y sin discusiones de
  estilo, con la herramienta adecuada según su extensión:
  - **Python** → [Black](https://pypi.org/project/black/).
  - **JSON** → el módulo `json` de la librería estándar (sin dependencias
    externas, siempre disponible).
  - **JavaScript/JSX/TypeScript/TSX/HTML/CSS/Markdown/YAML** →
    [Prettier](https://prettier.io/) (necesita `prettier` instalado:
    `npm install -g prettier`).
  - **C/C++** → `clang-format` (`apt install clang-format` o equivalente).
  - **Go** → `gofmt` (viene con la instalación de Go).
  - **Rust** → `rustfmt` (`rustup component add rustfmt`).
  - Si la herramienta externa correspondiente no está instalada, o el
    archivo tiene un error de sintaxis, se muestra un mensaje claro en la
    barra de estado en vez de fallar en silencio.
- **Búsqueda global en el proyecto** (`Ctrl+Shift+F` o
  `Ir → Buscar en el proyecto...`): busca un texto en todos los archivos
  de la carpeta abierta (salta `__pycache__`, `.git`, `node_modules`,
  etc.) y muestra cada coincidencia como `archivo:línea: contexto`; Enter
  o doble clic abre el archivo justo en esa línea.

### Fase 3: flujo completo de desarrollo

- **Diagrama de flujo en vivo** (panel "Diagrama de flujo"): elige una
  función del archivo activo (o "módulo completo") y presiona **Generar**.
  Se dibuja un diagrama con [Graphviz](https://graphviz.org/) — rombos
  para condiciones y bucles (con ramas "Sí"/"No" y flecha de "repite"),
  cajas para el resto de sentencias, en rojo las que cortan el flujo
  (`return`/`raise`/`break`/`continue`). Se genera en un hilo aparte para
  no congelar la interfaz. Incluye zoom (`+`/`−`) y **Exportar PNG...**.
  - **Python**: analiza el AST real del código (preciso).
  - **JavaScript/JSX/TypeScript/TSX, C, C++, Java, Go y PHP**: modo
    "genérico" basado en un análisis de texto (no hay un AST de verdad
    para cada uno de estos lenguajes). Reconoce `if`/`else`/`else if`,
    `for`, `while` y `return`/`break`/`continue`, y muestra el resto como
    cajas simples. Es una aproximación razonable para código típico, pero
    no tan rigurosa como el modo Python: no diagrama por dentro un
    `switch`/`do-while`, y necesita llaves `{ }` alrededor de los cuerpos
    de `if`/`for`/`while` para funcionar de forma fiable.
  - El resto de extensiones muestran un mensaje indicando que el diagrama
    no está disponible para ese tipo de archivo.
- **Ejecutar archivo actual** (`F5` o `Código → Ejecutar archivo actual`):
  guarda el archivo si tiene cambios y lo corre en una terminal **real**
  del sistema (ver arriba), eligiendo automáticamente el intérprete o
  compilador según la extensión: Python, Bash, JavaScript, TypeScript
  (compila con `tsc` y corre el resultado con `node`), Ruby, PHP, Perl,
  Lua, R y Go (intérpretes), y C, C++, Rust y Java (se compilan primero y
  luego se ejecuta el binario resultante, en un solo paso). Si el
  intérprete o compilador correspondiente no está instalado, la terminal
  muestra el típico error de "comando no encontrado" de bash.
- **Autoguardado**: cada 60 segundos, cualquier pestaña con cambios sin
  guardar y que ya tenga una ruta en disco se guarda sola (los archivos
  "sin título" nuevos no, porque antes necesitan que elijas dónde
  guardarlos).
- **Historial de versiones** (`Ctrl+Alt+H` o `Código → Historial de
  versiones...`): cada vez que un archivo se sobrescribe (al guardar
  manualmente o por autoguardado), se guarda automáticamente una copia de
  cómo estaba justo antes, en una carpeta oculta `.codeditor_history`
  junto al archivo (se conservan las últimas 50 versiones por archivo).
  El diálogo te deja ver cualquier versión anterior y restaurarla con un
  clic (la restauración en sí se puede deshacer con `Ctrl+Z`).
- **Generar comentarios de código** (`Ctrl+Alt+D` o `Código → Generar
  comentarios de código`): analiza el archivo Python activo con `ast` y
  agrega un comentario explicando en español qué hace, para **todo el
  código**, no solo las funciones:
  - Cada función y método (parámetros, si devuelve algo, qué excepciones
    puede lanzar).
  - Cada clase (de qué hereda, qué métodos define).
  - El resto de sentencias, tanto a nivel de módulo como dentro de
    funciones, condicionales y bucles: `if`/`elif`, `for`, `while`,
    `try`/`except`, `with`, `return`, `raise`, `assert`, `import`,
    asignaciones, llamadas a función sueltas, `break`/`continue`, etc.
  Cualquier línea que ya tenga un comentario justo encima se deja intacta
  — no se duplica. Las líneas en blanco, los `pass` y los docstrings (la
  cadena de texto al inicio de un módulo/clase/función) no se tocan, porque
  ya documentan por sí solos. Se ejecuta en un hilo aparte para no congelar
  la interfaz mientras analiza. Si configuras la clave de alguno de los
  proveedores de IA **gratuitos** (ver "IA gratuita" más abajo), los
  comentarios de funciones y métodos los redacta un modelo real en vez de
  las reglas offline; los de clases y del resto de sentencias siempre se
  generan por reglas (son muchos y cortos, así que no vale la pena
  consultar la IA para cada uno).

### Fase 4: cosas que no suelen traer los editores más usados

- **Copiloto de IA** (panel "Copiloto IA"): un chat conversacional,
  estilo "Claude Code", integrado en el editor — a diferencia de
  "Generar comentarios de código" (arriba), funciona con **cualquier
  lenguaje**, no solo Python.
  - **Chat**: debajo de la respuesta hay un campo de texto ("Pídele algo
    a la IA: explicar, responder una pregunta, o editar el código
    seleccionado...") donde se escribe lo que sea sobre el código
    seleccionado (o todo el archivo activo, si no hay selección), o una
    pregunta general. Si lo que se pide es una pregunta o explicación,
    la IA responde en texto libre; pero si lo que se pide implica
    **modificar el código** (agregar algo, corregir un error,
    refactorizar, etc.), la IA propone directamente la edición y aparece
    el botón **Aplicar cambios**, que reemplaza exactamente lo que se
    envió (la selección, o todo el documento) por la versión editada —
    se puede deshacer con `Ctrl+Z` como cualquier otro cambio. Las líneas
    que acaban de cambiar quedan resaltadas un momento, directamente en
    el editor, con un fondo verde semitransparente (no estorba leer ni
    seguir escribiendo ahí mismo) que se desvanece solo después de un
    par de segundos — así se nota a simple vista qué tocó la IA, sin
    dejar ninguna marca permanente. Si la IA
    no sigue el formato esperado para una edición, se muestra igual su
    respuesta en texto libre, pero sin la opción de aplicar nada
    automáticamente (para no arriesgarse a aplicar un "arreglo" mal
    interpretado). Cada turno (pedido y respuesta) se va acumulando en
    el panel como una conversación, sin borrar lo anterior. Si no hay
    ningún archivo abierto (o está vacío), el mensaje se envía igual,
    como una pregunta general sin código de contexto.
  - Botón **"Limpiar chat"** (junto a "Aplicar cambios"): borra toda la
    conversación mostrada y cualquier edición pendiente de aplicar, para
    empezar de cero — no toca el código ya aplicado en el editor,
    únicamente el historial de este panel.
  - **Atajos rápidos** (sin pasar por el chat): `Ctrl+Alt+E` o
    `Código → Explicar código (IA)` pide directamente una explicación
    del código seleccionado; `Ctrl+Alt+C` o `Código → Corregir código
    (IA)` pide directamente una corrección (también con el botón
    **Aplicar cambios** si la IA sigue el formato esperado). Son solo
    atajos al mismo flujo del chat — ya no tienen un botón propio en el
    panel.
  - **Código resaltado, estilo ChatGPT/DeepSeek**: cuando la respuesta
    incluye código (un fragmento corto en la explicación, o el código
    completo que el chat propone editar), se muestra en una tarjeta de
    fondo oscuro con fuente monoespaciada, separada del resto del texto
    — no como texto plano sin diferenciar. También se resaltan `nombres
    de variables o funciones` mencionados en línea y el **texto en
    negrita** que use el modelo.
  - **La edición propuesta se muestra como un diff** (no solo el código
    final): la línea que se va a quitar aparece tachada en **rojo**, y
    la que se va a agregar aparece en **verde** — igual que un diff de
    control de versiones — para ver de un vistazo qué cambia, sin tener
    que comparar a mano el código antes/después. Al presionar **Aplicar
    cambios**, el diff se reemplaza en el chat por el código final ya
    aplicado (sin las líneas rojas), para que el historial de la
    conversación no quede mostrando como "pendiente de quitar" algo que
    ya no está en el archivo.
  - Se ejecuta en un hilo aparte (la llamada de red puede tardar varios
    segundos) para no congelar la interfaz.
  - El panel muestra, debajo de la respuesta, **qué modelo contestó** y
    una **barra de progreso con el gasto de tokens** de esa respuesta
    (tokens de respuesta usados frente al límite disponible para esa
    llamada), cuando el proveedor reporta esa información.
  - **Cambio automático de modelo cuando uno se queda sin cuota**: si
    tienes varios modelos configurados (los 4 proveedores gratuitos
    fijos ya traen varios cada uno, y el proveedor personalizado puede
    tener la lista que quieras), y uno de ellos responde que se quedó
    sin cuota o límite de uso gratuito (HTTP 429/402, o un error de
    "rate limit"/"quota" en la respuesta), Tyrannus lo recuerda por unos
    10 minutos y, mientras tanto, las siguientes peticiones saltan
    directo al próximo modelo configurado, en vez de perder tiempo
    reintentando uno que ya se sabe que va a fallar. Pasado ese tiempo,
    se le vuelve a dar una oportunidad por si el límite ya se liberó
    (los límites de los routers gratuitos suelen renovarse solos). El
    modelo "Modelo: ..." que se muestra debajo de cada respuesta siempre
    refleja cuál terminó respondiendo.
  - A diferencia del auto-formateador o de "Generar comentarios de
    código", el Copiloto **no tiene modo sin internet**: necesita alguna
    clave de IA gratuita configurada, ya sea desde `Código →
    Configuración... → Copiloto de IA` (un **proveedor personalizado**:
    un router unificado compatible con OpenAI, como FreeLLMAPI, con un
    botón "Probar conexión" y una lista de modelos a probar) o por
    variable de entorno (ver "IA gratuita" más abajo) — sin ninguna de
    las dos, muestra un mensaje explicándolo en vez de fallar en
    silencio.
- **Sesión con memoria exacta**: al cerrar Tyrannus, se recuerda
  automáticamente qué archivos estaban abiertos, la posición exacta del
  cursor y del scroll (horizontal y vertical) de **cada uno**, y cuál
  pestaña estaba activa. La próxima vez que abras el editor, todo vuelve
  a quedar exactamente como lo dejaste — no solo "qué pestañas había",
  sino el punto exacto donde estabas trabajando en cada una. No requiere
  ninguna acción: se guarda solo al cerrar y se restaura solo al abrir
  (los archivos "sin título" que nunca se guardaron no se recuerdan,
  porque no hay nada que reabrir).
- **Búsqueda semántica** (`Ctrl+Alt+S` o `Ir → Búsqueda semántica...`):
  a diferencia de "Buscar en el proyecto" (que busca texto exacto),
  describes lo que buscas con tus propias palabras — "la función que
  valida el correo", "donde se ordena la lista de usuarios" — y se
  encuentran las funciones, métodos y clases del proyecto más
  relacionadas, aunque el nombre no coincida literalmente. Funciona en
  dos niveles, siempre de forma automática:
  1. Indexado y puntaje por palabras clave, offline y sin configurar nada:
     se analiza el proyecto con `ast`, extrayendo cada función/método/clase
     con su docstring, y se puntúa contra la consulta (con un pequeño
     diccionario de sinónimos español/inglés para términos comunes de
     programación, como "correo"/"email" o "borrar"/"eliminar"/"delete").
  2. Si configuraste la clave de alguno de los proveedores de IA
     **gratuitos** (ver "IA gratuita" más abajo), los mejores candidatos
     del paso anterior se le pasan al modelo para que los reordene por
     relevancia semántica real, entendiendo sinónimos y paráfrasis que el
     puntaje por palabras no captura. Si no hay IA configurada, o si la
     llamada falla, el resultado del paso 1 se usa tal cual.

### Fase 5: ideas que casi ningún editor trae (lienzo, borradores, línea de tiempo)

- **Mapa del proyecto** (panel lateral "Mapa del proyecto"): un lienzo con
  zoom y paneo libres donde cada archivo `.py` del proyecto aparece como
  una tarjeta que puedes arrastrar, conectada por líneas a los archivos
  que importa. Se genera solo al abrir una carpeta de proyecto, y también
  se **regenera automáticamente cada vez que guardas un archivo `.py`**
  dentro de ese proyecto (manual o por autoguardado) — detecta archivos
  nuevos o cambios en los imports sin que tengas que hacer nada, y
  conserva el zoom/paneo en el que estabas en vez de reencuadrar todo. El
  botón **"⟳ Regenerar mapa"** sigue ahí para forzarlo a mano cuando
  quieras (por ejemplo, tras borrar un archivo desde fuera del editor) —
  ese sí reencuadra el mapa completo.
  Rueda del mouse para hacer zoom, clic y arrastra el fondo para
  desplazarte, arrastra una tarjeta para reacomodarla (las líneas la
  siguen), **clic sencillo en una tarjeta ilumina a ella y a todos los
  archivos conectados directamente con ella** (las líneas que los unen
  también se iluminan) **y atenúa el resto del mapa**, para ver de un
  vistazo quién depende de quién sin perderse entre cientos de tarjetas —
  clic en un espacio vacío del lienzo quita el resaltado. **Doble clic en
  una tarjeta la abre en una pestaña normal** para editarla con
  precisión. Las dependencias se calculan analizando
  los `import`/`from ... import` de cada archivo con `ast` — es un
  análisis estático y aproximado (no un grafo de llamadas real, y no
  detecta imports dinámicos), pero da una idea bastante fiel de cómo se conectan
  los archivos en la gran mayoría de los casos. No reemplaza las
  pestañas: es un mapa para orientarte, la edición sigue siendo la de
  siempre. **Nada de esto mueve ni modifica ningún archivo real** — el
  mapa solo decide en qué posición del lienzo se dibuja cada tarjeta.

  El mapa se organiza de forma **jerárquica**, pensado para proyectos
  grandes con muchos archivos: los que de verdad se importan entre sí se
  agrupan en "islas" y se acomodan en columnas, de izquierda (los
  archivos "raíz", los que nadie más importa — normalmente los puntos de
  entrada) a derecha (sus dependencias, nivel por nivel), como un
  diagrama de arquitectura en vez de una nube de puntos. Cuando hay
  varias islas sin relación entre sí, se dibujan una junto a otra, cada
  una con su propia jerarquía interna. Los archivos que **no se conectan
  con ningún otro** (ni importan a nadie del proyecto ni son importados
  por nadie) se separan claramente del resto: quedan más abajo, con
  borde punteado y en un tono más apagado, debajo de una línea
  discontinua con la etiqueta "Sin conexión detectada con otros archivos
  del proyecto" — y el contador de arriba del panel dice cuántos grupos
  conectados hay y cuántos archivos quedaron aislados.
- **Borradores vivos**: al crear un archivo nuevo (`Ctrl+N`), en vez de
  quedar en texto plano hasta que lo guardes con una extensión, el editor
  **detecta el lenguaje mientras escribes** (Python, JavaScript, HTML,
  CSS, Bash, Rust, JSON o Markdown) usando un conjunto de reglas propio
  (no el adivinador genérico de Pygments, que resultó poco confiable con
  fragmentos cortos) y activa el resaltado, el autocompletado (Jedi para
  Python) y el linter correspondientes al instante — avisando en la barra
  de estado qué detectó. En cuanto guardas el archivo con un nombre real,
  la detección automática se desactiva (tu extensión manda).
- **Línea de tiempo** (panel inferior "Línea de tiempo"): una barra
  deslizante tipo línea de tiempo de video para el archivo activo, con
  una instantánea grabada cada pocos segundos mientras editas. Desliza
  para viajar a cualquier punto anterior — y si sigues escribiendo desde
  ahí, las instantáneas que habías superado **no se borran**: quedan más
  atrás en la misma línea de tiempo, alcanzables deslizando hasta ese
  punto de nuevo. Vive solo en memoria durante la sesión (con un tope de
  instantáneas por archivo, para no crecer sin límite); no reemplaza
  "Historial de versiones..." (que sí persiste en disco entre sesiones),
  es un historial más fino y de corto plazo, pensado para moverte dentro
  de una misma sesión de trabajo.

### Fase 6: comentarios sobre el código, al estilo de los comentarios en un PDF

- **Comentarios** (panel lateral "Comentarios"): selecciona un bloque de
  código (una línea, varias, o solo un fragmento) y usa **clic derecho →
  "Agregar comentario..."** (o `Ctrl+Alt+M`) para dejarle una nota — como
  cuando resaltas un texto en un lector de PDF y le añades un comentario.
  El bloque queda marcado con un resaltado amarillo translúcido en el
  editor, y la nota aparece como una tarjeta en el panel "Comentarios",
  con la línea, un fragmento del código y tu texto. **Haz clic en una
  tarjeta** para saltar directo a ese bloque en el editor (y centrarlo en
  pantalla); **"Resolver"** la quita — del panel y del resaltado en el
  código — igual que resolver un comentario en un PDF o en Google Docs.
  El panel muestra los comentarios del archivo que tienes abierto en la
  pestaña activa (cambia solo al cambiar de pestaña).

  Cada tarjeta tiene también un botón **"Editar"**, para cambiar el texto
  de la nota sin tocar el bloque de código al que está ligada (la
  posición no se mueve). Además, en el **margen de números de línea**
  aparece una pequeña viñeta dorada (💬) en la primera línea de cada
  bloque comentado: esa viñeta funciona como un **interruptor** del panel
  "Comentarios" — si no se está viendo (está cerrado, o tabificado detrás
  de otra pestaña como Mapa del proyecto), un clic lo trae al frente y
  resalta ahí esa tarjeta; si ya se está viendo, el siguiente clic lo
  esconde. Útil para consultar la nota sin perder de vista el bloque de
  código (a diferencia de hacer clic en la tarjeta, que sí mueve el
  cursor).

  Solo puedes comentar sobre un archivo que **ya esté guardado** en disco
  (el comentario queda ligado a esa ruta), y **persisten entre
  sesiones**: se guardan apenas los creas, y también cada vez que guardas
  o cierras el archivo (para que la posición quede al día si editaste
  código por encima o por debajo del bloque comentado). Mientras el
  archivo está abierto, el bloque comentado se sigue con precisión
  aunque insertes o borres líneas en cualquier otra parte del archivo; si
  cierras Tyrannus y el archivo cambió entre sesiones (por ejemplo, lo
  editó otro programa) de modo que la línea guardada ya no coincide,
  Tyrannus intenta reubicar el comentario buscando ese fragmento de
  código en el texto actual — mejor esfuerzo, igual que el resto de los
  análisis "aproximados" del proyecto (como el Mapa del proyecto): si el
  fragmento cambió por completo, el comentario no se pierde, simplemente
  queda anclado a la línea guardada. Renombrar el archivo desde el editor
  migra sus comentarios a la ruta nueva automáticamente.

## Instalación (en tu Linux: Debian, Ubuntu, Kali, Mint, etc.)

```bash
# 1. Copia la carpeta "codeditor" (este proyecto) a tu VM, por ejemplo a ~/codeditor

# 2. Instala las dependencias de Python
cd ~/codeditor
pip install --break-system-packages -r requirements.txt

# 3. Instala Graphviz (necesario para el diagrama de flujo; el paquete de
#    Python por sí solo no alcanza, necesita el binario 'dot'):
sudo apt install graphviz

# 3b. (Opcional) para ejecutar (F5), formatear o resaltar lenguajes más
#     allá de Python/Bash/JS/HTML/CSS, instala lo que necesites según el
#     lenguaje — Tyrannus funciona igual sin ellos, simplemente esa
#     función concreta muestra un mensaje pidiendo instalar lo que falte:
sudo apt install gcc g++ default-jdk golang-go php-cli perl ruby \
                  clang-format rustc cargo
npm install -g prettier typescript
rustup component add rustfmt    # si usas rustup en vez del rustc de apt

# 4. (Opcional) para usar IA real en "Generar comentarios de código" y en
#    el traductor de lenguaje natural -> bash, exporta la clave de UN
#    proveedor GRATUITO (ver la sección "IA gratuita" más abajo). No hace
#    falta instalar nada más: se usa solo la librería estándar de Python.
export OPENROUTER_API_KEY="tu-clave-gratuita-aqui"
```

### IA gratuita (opcional)

El Copiloto de IA (Explicar/Corregir código) **siempre** necesita un modelo de
IA real — no tiene reglas offline. "Generar comentarios de código" y el
traductor de lenguaje natural a bash sí funcionan sin internet gracias a sus
reglas offline, pero dan respuestas más naturales si los conectas a un modelo
de IA real. En los tres casos, nunca se requiere un servicio de pago.

**La forma más fácil: regístrala desde la interfaz.** `Código →
Configuración... → pestaña "Copiloto de IA"` solo pide un **proveedor
personalizado**: cualquier endpoint compatible con el formato
`/chat/completions` de OpenAI que use **una sola clave unificada** — por
ejemplo un router unificado como FreeLLMAPI corriendo en tu propia máquina
(`http://localhost:3001`, o la dirección que tengas configurada), que a su
vez reparte esa clave entre OpenAI, Anthropic, Google, etc. según cómo lo
hayas configurado tú. Como esa clave ya da acceso a varios modelos a la vez,
no hace falta configurar un proveedor distinto por cada uno: solo se va
armando la lista de modelos que quieras que Tyrannus pruebe. Para conectarlo:

1. Abre tu router unificado (p. ej. FreeLLMAPI) y copia su **URL base** y su
   **clave de API unificada** (en FreeLLMAPI: pestaña "Claves" → "Clave de
   API unificada").
2. En Tyrannus, `Configuración... → Copiloto de IA`:
   - **URL del endpoint**: la URL base de tu router (por ejemplo
     `http://localhost:3001`) — no hace falta escribir el sufijo
     `/v1/chat/completions` a mano, Tyrannus lo completa solo; si ya lo
     escribiste completo, también funciona igual.
   - **Clave de API**: la clave unificada que copiaste.
   - **Modelos a usar**: presiona **Obtener modelos disponibles** para que
     Tyrannus consulte el endpoint `/models` de tu router (con la URL y la
     clave de arriba) y te muestre, en una lista desplegable, los
     identificadores que de verdad tienes disponibles con esa clave —
     elige uno y presiona **Agregar de la lista**. Si tu router no
     implementa ese endpoint, puedes escribir el identificador a mano
     (revisa su pestaña "Modelos", o prueba con `auto` si no sabes cuál
     usar) y presionar **Añadir modelo**. De cualquiera de las dos formas,
     puedes repetir para agregar varios: se prueban EN ORDEN hasta que uno
     responda, y se puede quitar cualquiera con **Quitar modelo
     seleccionado**. Si no agregas ninguno, se usa `auto` por defecto.
3. Presiona **Probar conexión** para confirmar que responde antes de guardar
   (reporta cuál de los modelos de la lista fue el que contestó). Cualquier
   edición limpia el resultado de la prueba anterior, para que no quede un
   mensaje viejo pegado en pantalla.
4. **Aceptar** guarda todo (queda en tu perfil de este equipo, igual que el
   tema o la fuente elegidos) y las dos funciones de IA empiezan a usarlo de
   inmediato, sin reiniciar el editor.

**La forma clásica: variables de entorno**, por si prefieres no pasar por la
interfaz (siguen funcionando igual, y si configuras varias se van probando en
orden hasta que una responda; el proveedor personalizado, si lo configuraste,
se prueba primero):

| Variable de entorno   | Proveedor      | Dónde conseguir la clave gratis                  |
|------------------------|----------------|---------------------------------------------------|
| `OPENROUTER_API_KEY`   | OpenRouter     | https://openrouter.ai/keys (sin tarjeta; da acceso a varios modelos marcados `:free` — Llama, Gemini, Mistral, Qwen...) |
| `GROQ_API_KEY`         | Groq           | https://console.groq.com/keys (sin tarjeta, muy rápido) |
| `GEMINI_API_KEY`       | Google Gemini  | https://aistudio.google.com/apikey (nivel gratuito de Google AI Studio) |
| `HF_API_TOKEN`         | Hugging Face   | https://huggingface.co/settings/tokens (nivel gratuito) |

```bash
# Ejemplo, con OpenRouter:
export OPENROUTER_API_KEY="sk-or-v1-..."

# Para que quede guardado entre sesiones, agrégalo a tu ~/.bashrc:
echo 'export OPENROUTER_API_KEY="sk-or-v1-..."' >> ~/.bashrc
source ~/.bashrc
```

Una clave guardada desde `Configuración...` tiene prioridad sobre la misma
variable ya exportada a mano; si el campo de la interfaz queda vacío, la
variable de entorno exportada sigue funcionando igual que antes (no hace
falta tocar nunca `Configuración...` si prefieres manejarlo todo por
variables de entorno). Si no hay ninguna clave configurada por ningún medio,
o si el proveedor falla (sin internet, modelo caído, límite de uso agotado),
"Generar comentarios de código" y el traductor de lenguaje natural usan
automáticamente sus reglas offline — nunca se caen ni se quedan esperando; el
Copiloto de IA, al no tener modo offline, muestra en ese caso un mensaje
explicándolo.

## Uso

```bash
cd ~/codeditor
python3 main.py                 # abre sin archivo, en la carpeta actual
python3 main.py mi_script.py    # abre un archivo directamente
python3 main.py /ruta/proyecto  # abre una carpeta en el explorador lateral
```

## Lanzador (para no escribir `python3 main.py` cada vez)

Corre esto **una sola vez** desde la carpeta del proyecto:

```bash
cd ~/codeditor
bash install_launcher.sh
source ~/.bashrc
```

Esto crea:
- Un comando `tyrannus` disponible en cualquier terminal (abre la app directo).
- Un acceso directo "Tyrannus Code Editor" en el menú de aplicaciones de Kali, con el
  logo de Tyrannus (`codeditor/assets/icon.png`) como ícono — el mismo
  que ya se ve en la barra de tareas/ventana al abrir la app.
- Si existe `~/Desktop`, también un ícono ahí (puede pedirte "Permitir lanzar"
  la primera vez, clic derecho sobre el ícono).

Si ya tenías instalado el lanzador de una versión anterior de Tyrannus,
este mismo script quita esos accesos viejos para que no queden duplicados.
Tus preferencias guardadas (tema, sesión, claves de IA) se trasladan solas
la primera vez que abras Tyrannus — no hace falta volver a configurarlas.

Después de eso, para abrir el editor solo necesitas escribir:
```bash
tyrannus                  # sin archivo
tyrannus mi_script.py     # abriendo un archivo
tyrannus /ruta/proyecto   # abriendo una carpeta
```
o buscar "Tyrannus Code Editor" en el menú de aplicaciones.

## Prueba automática (smoke test)

Antes de usarlo a diario, puedes correr una prueba automática que abre la
ventana, escribe código en varios lenguajes, guarda un archivo, ejecuta un
comando en la terminal y prueba el traductor de lenguaje natural — todo solo,
sin que tengas que hacer nada. Si algo falla, te dice exactamente qué:

```bash
python3 smoke_test.py
```

Si todo sale bien verás al final:
```
=== TODO OK, SIN EXCEPCIONES ===
```

## Estructura del proyecto

```
codeditor/
├── main.py                  # punto de entrada
├── requirements.txt
├── smoke_test.py             # prueba automática end-to-end
├── test_logic.py             # pruebas de la lógica sin interfaz gráfica
└── codeditor/
    ├── main_window.py        # ventana principal: pestañas, sidebar, docks
    ├── editor_widget.py       # el editor de texto en sí (números de línea,
    │                          #   autocompletado, autocierre de pares, etc.)
    ├── highlighter.py         # resaltado de sintaxis con Pygments (con temas)
    ├── completer.py           # motor de autocompletado (Jedi + genérico)
    ├── keywords.py            # listas de palabras clave por lenguaje
    ├── nl2bash.py             # traductor lenguaje natural -> comando Linux
    ├── theme_manager.py        # temas, fuentes y persistencia de preferencias
    ├── settings_dialog.py      # diálogo de Preferencias (tema/fuente/tamaño)
    ├── fuzzy.py                # coincidencia difusa (paleta de comandos / ir a archivo)
    ├── command_palette.py      # Paleta de comandos (Ctrl+Shift+P) e Ir a archivo (Ctrl+P)
    ├── snippets.py              # snippets con tab-stops (${1:...}, $0)
    ├── linter.py                # linter asíncrono (pyflakes) en QThread
    ├── formatter.py             # auto-formateador (Black/json/prettier/clang-format/gofmt/rustfmt)
    ├── run_commands.py          # arma el comando de "Ejecutar" (F5) según el lenguaje
    ├── search_dialog.py         # búsqueda global de texto en el proyecto
    ├── flowchart.py              # AST -> Graphviz (diagrama de flujo, Python)
    ├── flowchart_generic.py      # diagrama de flujo "genérico" (JS/TS, C/C++, Java, Go, PHP)
    ├── flowchart_panel.py        # panel del diagrama de flujo (dock)
    ├── history.py                # snapshots de versiones por archivo
    ├── history_dialog.py         # diálogo "Historial de versiones..."
    ├── doc_generator.py           # genera comentarios de funciones (reglas o IA)
    ├── ai_copilot.py               # Copiloto IA: explicar/corregir código (cualquier lenguaje)
    ├── copilot_panel.py             # panel del Copiloto IA (dock)
    ├── free_llm.py                # cliente de IA gratuita (OpenRouter/Groq/Gemini/HF/personalizado)
    ├── ai_settings.py              # claves de IA guardadas desde Configuración... (QSettings)
    ├── session_manager.py          # sesión con memoria exacta (archivos, cursor, scroll)
    ├── semantic_search.py          # búsqueda semántica: indexado AST + puntaje + IA opcional
    ├── semantic_search_dialog.py   # diálogo "Búsqueda semántica..."
    ├── lang_detect.py              # borradores vivos: detecta el lenguaje por contenido
    ├── timeline_panel.py           # panel "Línea de tiempo" (instantáneas en memoria)
    ├── project_dependency_graph.py # analiza imports entre archivos + layout del mapa
    ├── project_map_panel.py        # panel "Mapa del proyecto" (lienzo con zoom/paneo)
    ├── code_comments.py            # comentarios sobre bloques de código (persistencia)
    └── comments_panel.py           # panel "Comentarios" (tarjetas, saltar/resolver)
```

## Atajos de teclado

- `Ctrl+N` — nuevo archivo ("borrador vivo": detecta el lenguaje solo,
  mientras escribes, antes de que lo guardes con un nombre)
- `Ctrl+Alt+N` — nuevo archivo dentro del proyecto abierto
- `Ctrl+O` — abrir archivo
- `Ctrl+S` — guardar
- `Ctrl+Shift+S` — guardar como
- `Ctrl+Alt+R` — recargar el archivo actual desde el disco (por si algo lo
  modificó por fuera del editor); si hay cambios sin guardar, pregunta antes
  de descartarlos
- `Ctrl+Espacio` — forzar autocompletado
- `Ctrl+D` — seleccionar siguiente ocurrencia de la palabra/selección actual
- `Ctrl+P` — ir a archivo (buscador difuso del proyecto)
- `Ctrl+Shift+P` — paleta de comandos
- `F2` (con un archivo seleccionado en el explorador) — renombrar en línea
- Doble clic sobre una pestaña — renombrarla en el momento
- `Ctrl+Alt+F` — formatear el documento Python activo (Black)
- `Ctrl+Shift+F` — buscar texto en todo el proyecto abierto
- `Ctrl+Alt+S` — búsqueda semántica: describe en lenguaje natural lo que
  buscas (p. ej. "la función que valida el correo") y encuentra el código
  relacionado aunque no coincida literalmente con el texto
- `F5` — ejecutar el archivo actual en una terminal real del sistema
- `Ctrl+Alt+H` — abrir el historial de versiones del archivo actual
- `Ctrl+Alt+D` — generar comentarios explicando todo el código del archivo actual
- `Ctrl+Alt+M` — agregar un comentario sobre el bloque de código seleccionado,
  al estilo de un comentario en un PDF (también disponible por clic derecho
  sobre la selección); requiere el archivo ya guardado
- `Ctrl+Alt+E` — Copiloto IA: explicar el código seleccionado (o todo el archivo)
- `Ctrl+Alt+C` — Copiloto IA: corregir errores en el código seleccionado (o todo el archivo)
- `Ctrl++` (o `Ctrl+=`) / `Ctrl+-` — aumentar/disminuir el tamaño de letra de
  todos los editores abiertos (también en el menú "Ver" y en la paleta de
  comandos); queda guardado para la próxima vez que abras Tyrannus

## Limitaciones conocidas / ideas para mejorar

- El resaltado de sintaxis tokeniza línea por línea (más rápido, pero no
  detecta construcciones que abarcan varias líneas, como comentarios de
  bloque `/* ... */` en CSS/JS o docstrings triples en Python de forma
  perfecta en todos los casos).
- El panel de terminal necesita tener instalado al menos uno de estos
  emuladores: `x-terminal-emulator`, `mate-terminal`, `gnome-terminal`,
  `xfce4-terminal`, `konsole`, `tilix` o `xterm`. Si no encuentra ninguno,
  te lo avisa claramente en el panel.
- El traductor de lenguaje natural offline cubre instrucciones comunes en
  español; para cobertura total de cualquier instrucción, conviene activar
  el modo con IA gratuita (ver "IA gratuita" más arriba).
- El linter (pyflakes) solo analiza archivos Python por ahora; para otros
  lenguajes el panel "Problemas" simplemente no muestra nada.
- El auto-formateador para lenguajes distintos de Python/JSON depende de
  un binario externo instalado en el sistema (Prettier, clang-format,
  gofmt o rustfmt, según el caso); si no está instalado, aparece un
  mensaje indicando cuál instalar.
- La ayuda de firma (signature help) también es exclusiva de Python (vía
  Jedi).
- El diagrama de flujo es preciso (basado en el AST real) solo para
  Python; es una representación simplificada del control de flujo (no un
  grafo de flujo de control formal): fiel para if/for/while/try/return/
  break/continue, pero no intenta modelar cosas como `with`,
  comprensiones de lista con efectos secundarios o generadores en todo
  detalle. Para JavaScript/TypeScript, C/C++, Java, Go y PHP el diagrama
  usa un modo "genérico" basado en texto (no AST) — ver la sección de
  arriba para sus limitaciones específicas. El resto de lenguajes no
  tienen diagrama de flujo todavía.
- "Ejecutar archivo actual" corre el script/binario con el intérprete o
  compilador del sistema (no activa entornos virtuales de Python
  automáticamente, y para Java asume que el nombre de la clase pública
  coincide con el nombre del archivo, la convención estándar); si usas un
  venv de Python, actívalo antes de abrir el editor desde esa terminal, o
  ejecuta el archivo manualmente en una terminal con la ruta de tu venv.
- "Generar comentarios de código" también es exclusivo de Python por ahora
  (se apoya en `ast`); en modo offline (sin ninguna clave de IA gratuita
  configurada) los comentarios de funciones son frases cortas generadas por
  reglas simples, no un resumen profundo de la lógica interna — para eso
  conviene activar el modo con IA gratuita. Los comentarios de clases y del
  resto de sentencias (if/for/while/try/return/asignaciones...) siempre son
  por reglas, con o sin IA configurada. En archivos grandes puede generar
  muchos comentarios de una sola vez — conviene revisarlos y ajustar a mano
  los que quieras resumir o quitar.
- Los proveedores de IA gratuitos (OpenRouter, Groq, Gemini, Hugging Face)
  pueden cambiar de vez en cuando qué modelos ofrecen gratis o imponer
  límites de uso; si `codeditor/free_llm.py` falla con todos, revisa que el
  nombre del modelo siga vigente en el panel del proveedor y ajústalo ahí si
  hace falta (la lista está al principio del archivo).


## Descargar la versión portable

No hace falta instalar nada para probar Tyrannus: en la pestaña
[**Releases**](https://github.com/iscapale/Tyrannus/releases) de este
repositorio (o directo en
https://github.com/iscapale/Tyrannus/releases/tag/v1.0.0) hay un `.zip`
ya compilado para cada sistema operativo, bajo "Assets":

- **`Tyrannus-windows.zip`**: descomprimir y ejecutar `Tyrannus.exe` con
  doble clic.
- **`Tyrannus-linux.zip`**: descomprimir y correr `run.sh` (si hace
  falta, dale permisos de ejecución primero con `chmod +x run.sh`).
- **`Tyrannus-macos.zip`**: descomprimir y correr `run_macos.sh`, o abrir
  directamente `Tyrannus.app` si está dentro de la carpeta descomprimida.

Son versiones portables y autocontenidas: no requieren tener Python ni
ninguna dependencia instalada aparte.

## Advertencias al abrir el ejecutable portable

Los builds de `Tyrannus-windows` y `Tyrannus-macos` generados por GitHub
Actions **no están firmados digitalmente** (firmar cuesta dinero: un
certificado de code signing en Windows, o una cuenta de desarrollador
Apple de 99 USD/año), así que la primera vez que los abras es normal que
el sistema operativo muestre una advertencia:

- **Windows (SmartScreen)**: aparece "Windows protegió su PC". Hacé clic
  en **"Más información"** y luego en **"Ejecutar de todas formas"**.
- **macOS (Gatekeeper)**: aparece que la app está "dañada" o que no se
  puede abrir porque es de un desarrollador no identificado. Abrí
  **Preferencias del Sistema → Privacidad y seguridad** y buscá el botón
  **"Abrir de todas formas"** junto al mensaje sobre Tyrannus, o ejecutá
  en una terminal: `xattr -cr Tyrannus.app` antes de abrirlo.

Esto no significa que el ejecutable tenga un virus: es la advertencia
estándar de ambos sistemas para cualquier programa sin firma digital.
