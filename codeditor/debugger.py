"""
Depurador real para Python, usando debugpy (el mismo motor que usa VS
Code) sobre el Debug Adapter Protocol (DAP) — el protocolo estándar que
hablan los depuradores de VS Code, y que por igual hablan los
depuradores instalables de otros lenguajes (Node, C++, Go, Java...).
Esto es justamente lo que preguntaste: "¿hay debuggers que se pueden
descargar e instalar en el editor?" — sí, y funcionan así: cada lenguaje
tiene su propio "adaptador de depuración" instalable aparte (debugpy
para Python, vscode-js-debug para Node, codelldb para C/C++, etc.), pero
todos hablan el MISMO protocolo (DAP). Por eso este archivo separa dos
capas:
  - DAPClient: el cliente genérico del protocolo (no sabe nada de
    Python ni de debugpy en particular) — se podría reusar tal cual
    para conectar con el adaptador de debugging de otro lenguaje.
  - PythonDebugSession: la parte específica de Python, que sabe cómo
    arrancar debugpy y maneja la secuencia de arranque (initialize →
    breakpoints → configurationDone) y los comandos de depuración
    (continuar, step over/into/out, pedir stack y variables).

Cómo funciona debugpy, en criollo:
  1. Se lanza `python -m debugpy --listen <puerto> --wait-for-client
     <script.py>` como un proceso aparte: ese proceso corre tu script,
     pero se queda esperando a que alguien (este editor) se conecte por
     ese puerto antes de arrancar de verdad.
  2. Este editor se conecta a ese puerto como un cliente DAP (el mismo
     protocolo que usa VS Code) y le manda los breakpoints y la señal de
     "ya terminé de configurar todo" (configurationDone).
  3. A partir de ahí, cada vez que el programa llega a un breakpoint, el
     proceso debugpy lo pausa y avisa (evento 'stopped'), y este editor
     puede pedirle el stack, las variables, o decirle que siga, que dé
     un paso, que entre en la función, o que salga de ella.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

from PyQt5.QtCore import QObject, pyqtSignal

from .runtime_python import system_python_bin


# ---------------------------------------------------------------------- #
# Capa 1: cliente DAP genérico (protocolo "Content-Length: N\r\n\r\n<json>")
# ---------------------------------------------------------------------- #
def _try_parse_one(buf: bytes):
    """Intenta sacar UN mensaje DAP completo del buffer acumulado.
    Devuelve (mensaje_dict_o_None, buffer_restante, se_consumió_algo)."""
    sep = b"\r\n\r\n"
    idx = buf.find(sep)
    if idx == -1:
        return None, buf, False
    header = buf[:idx].decode("ascii", "replace")
    length = None
    for line in header.split("\r\n"):
        if line.lower().startswith("content-length:"):
            try:
                length = int(line.split(":", 1)[1].strip())
            except ValueError:
                return None, buf, False
    if length is None:
        return None, buf, False
    start = idx + len(sep)
    if len(buf) < start + length:
        return None, buf, False
    body = buf[start:start + length]
    remaining = buf[start + length:]
    try:
        message = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError:
        message = {}
    return message, remaining, True


class DAPClient(QObject):
    """Cliente DAP mínimo pero genérico: no sabe nada de Python ni de
    debugpy, solo habla el protocolo por un socket TCP. Un hilo aparte
    lee del socket sin parar y emite una señal Qt por cada mensaje
    (evento o respuesta) que llega, así la interfaz nunca se bloquea
    esperando al depurador."""

    messageReceived = pyqtSignal(dict)
    connectionLost = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._sock = None
        self._seq = 0
        self._lock = threading.Lock()
        self._reader_thread = None
        self._running = False

    def connect_to(self, host, port, timeout=5.0):
        """Se conecta reintentando (el adaptador de depuración puede
        tardar un instante en abrir su socket de escucha). Importante:
        esta es la ÚNICA conexión que se intenta — algunos adaptadores
        de depuración (debugpy incluido) asumen un solo cliente, así que
        "probar" la conexión y volver a conectar después confundiría al
        adaptador (la primera conexión, aunque se cierre enseguida,
        cuenta como "ya se conectó el cliente")."""
        deadline = time.time() + timeout
        last_exc = None
        while time.time() < deadline:
            try:
                self._sock = socket.create_connection((host, port), timeout=1.0)
                break
            except OSError as exc:
                last_exc = exc
                time.sleep(0.15)
        else:
            raise last_exc or OSError("No se pudo conectar al depurador.")
        self._sock.settimeout(None)
        self._running = True
        self._reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self._reader_thread.start()

    def _read_loop(self):
        buf = b""
        try:
            while self._running:
                chunk = self._sock.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while True:
                    message, buf, consumed = _try_parse_one(buf)
                    if not consumed:
                        break
                    if message and self._running:
                        try:
                            self.messageReceived.emit(message)
                        except RuntimeError:
                            # El objeto Qt ya se destruyó (p. ej. se cerró
                            # la sesión justo en este instante) — no hay
                            # nada más que hacer, simplemente se termina
                            # este hilo lector.
                            return
        except OSError:
            pass
        finally:
            was_running = self._running
            self._running = False
            if was_running:
                try:
                    self.connectionLost.emit("La conexión con el depurador se cerró.")
                except RuntimeError:
                    pass

    def send_request(self, command, arguments=None):
        """Manda un request DAP y devuelve su número de secuencia (seq) —
        la respuesta llegará más tarde por messageReceived, con
        request_seq == este número."""
        if not self._sock:
            return None
        with self._lock:
            self._seq += 1
            seq = self._seq
            msg = {"seq": seq, "type": "request", "command": command}
            if arguments is not None:
                msg["arguments"] = arguments
            body = json.dumps(msg).encode("utf-8")
            header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
            try:
                self._sock.sendall(header + body)
            except OSError:
                return None
        return seq

    def close(self):
        self._running = False
        try:
            if self._sock:
                self._sock.close()
        except OSError:
            pass
        if self._reader_thread and self._reader_thread.is_alive():
            self._reader_thread.join(timeout=2.0)


def _free_tcp_port():
    """Reserva un puerto TCP libre del sistema (bind a puerto 0, leer
    cuál asignó el SO, y soltarlo) — se lo pasamos a debugpy para que
    escuche justo ahí."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


# ---------------------------------------------------------------------- #
# Capa 2: sesión de depuración de Python, sobre debugpy
# ---------------------------------------------------------------------- #
class PythonDebugSession(QObject):
    """Arranca y maneja una sesión de depuración de un script Python con
    debugpy. Expone señales de alto nivel (stopped, output, terminated,
    exited) para que la UI no tenga que conocer el protocolo DAP en
    absoluto."""

    started = pyqtSignal()
    stopped = pyqtSignal(dict)       # {"reason", "threadId", "description"...}
    continued = pyqtSignal()
    output = pyqtSignal(str, str)    # (categoría: "stdout"/"stderr"/..., texto)
    terminated = pyqtSignal()
    exited = pyqtSignal(int)         # código de salida del programa
    errorOccurred = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._client = None
        self._proc = None
        self._seq_to_kind = {}         # seq -> "initialize"/"configurationDone"/...
        self._pending_callbacks = {}   # seq -> callable(body)
        self._initialized_event_seen = False
        self._breakpoints_sent = False
        self._current_thread_id = None
        self._script_path = None

    # -- arranque ----------------------------------------------------- #
    def _resolve_python_bin(self, python_executable=None):
        """El intérprete que se usará para lanzar `python -m debugpy`
        (ver runtime_python.system_python_bin para el porqué)."""
        return python_executable or system_python_bin()

    def debugpy_available(self, python_bin=None):
        """Si vamos a depurar con ESTE MISMO intérprete (uso normal), basta
        con intentar importar debugpy acá adentro: es rápido y, al ser el
        mismo proceso que luego se lanzará, el resultado es válido.

        Pero si `python_bin` es un intérprete DISTINTO (build portable, o
        un intérprete explícito como el de un venv del proyecto), debugpy
        puede estar disponible ACÁ (viene empaquetado con Tyrannus) y sin
        embargo faltar en ese otro Python — así que ahí se comprueba
        lanzándolo de verdad con `-c "import debugpy"`."""
        python_bin = python_bin or self._resolve_python_bin()
        if python_bin == sys.executable and not getattr(sys, "frozen", False):
            try:
                import debugpy  # noqa: F401
                return True
            except ImportError:
                return False
        try:
            result = subprocess.run(
                [python_bin, "-c", "import debugpy"],
                capture_output=True, timeout=5,
            )
            return result.returncode == 0
        except Exception:
            return False

    def start(self, script_path, cwd=None, breakpoints=None, python_executable=None):
        """breakpoints: dict {ruta_absoluta: [números_de_línea]}."""
        python_bin = self._resolve_python_bin(python_executable)
        if not self.debugpy_available(python_bin):
            self.errorOccurred.emit(
                f"No se encontró el paquete 'debugpy' instalado para '{python_bin}'. "
                f"Instalalo con:\n    {python_bin} -m pip install debugpy"
            )
            return False

        self._script_path = script_path
        self._breakpoints = breakpoints or {}
        self._breakpoints_sent = False
        port = _free_tcp_port()

        env = dict(os.environ)
        # Evita que debugpy avise (o, en algunas versiones, se pierda
        # algún breakpoint) por los "módulos congelados" que trae Python
        # de fábrica desde la 3.11 — ver advertencia de debugpy.
        env["PYDEVD_DISABLE_FILE_VALIDATION"] = "1"
        try:
            self._proc = subprocess.Popen(
                [python_bin, "-Xfrozen_modules=off", "-m", "debugpy",
                 "--listen", f"127.0.0.1:{port}",
                 "--wait-for-client", script_path],
                cwd=cwd or os.path.dirname(script_path) or None,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, env=env,
            )
        except OSError as exc:
            self.errorOccurred.emit(f"No se pudo lanzar debugpy: {exc}")
            return False

        # Reenviar la salida del proceso de debugpy (incluida la de tu
        # script) como eventos 'output' propios, en un hilo aparte — así
        # no se pierde nada de lo que imprime el programa mientras se
        # arma la conexión DAP.
        threading.Thread(target=self._pump_process_output, daemon=True).start()

        self._client = DAPClient()
        self._client.messageReceived.connect(self._on_message)
        self._client.connectionLost.connect(lambda reason: self.terminated.emit())
        try:
            self._client.connect_to("127.0.0.1", port, timeout=10.0)
        except OSError as exc:
            self.errorOccurred.emit(f"No se pudo conectar con debugpy: {exc}")
            return False

        self._client.send_request("initialize", {
            "clientID": "tyrannus",
            "adapterID": "debugpy",
            "pathFormat": "path",
            "linesStartAt1": True,
            "columnsStartAt1": True,
            "supportsVariableType": True,
        })
        return True

    def _pump_process_output(self):
        if not self._proc or not self._proc.stdout:
            return
        for line in self._proc.stdout:
            self.output.emit("stdout", line)
        try:
            code = self._proc.wait(timeout=5)
            self.exited.emit(code)
        except Exception:
            pass

    # -- manejo de mensajes entrantes ---------------------------------- #
    def _on_message(self, msg):
        msg_type = msg.get("type")
        if msg_type == "event":
            self._handle_event(msg)
        elif msg_type == "response":
            self._handle_response(msg)

    def _handle_event(self, msg):
        event = msg.get("event")
        body = msg.get("body", {}) or {}
        if event == "initialized":
            self._send_breakpoints_then_configure()
        elif event == "stopped":
            self._current_thread_id = body.get("threadId")
            self.stopped.emit(body)
        elif event == "continued":
            self.continued.emit()
        elif event == "output":
            self.output.emit(body.get("category", "stdout"), body.get("output", ""))
        elif event == "terminated":
            self.terminated.emit()
        elif event == "exited":
            self.exited.emit(body.get("exitCode", 0))

    def _handle_response(self, msg):
        request_seq = msg.get("request_seq")
        callback = self._pending_callbacks.pop(request_seq, None)
        if callback:
            callback(msg.get("body", {}) or {}, msg.get("success", False))
        command = msg.get("command")
        if command == "initialize":
            # El proceso ya está corriendo (se lanzó con --wait-for-client,
            # no hace falta un 'launch'), pero igual hay que mandar un
            # 'attach' — es lo que le dispara a debugpy el evento
            # 'initialized' (recién ahí acepta los breakpoints).
            self._client.send_request("attach", {
                "justMyCode": False,
                "redirectOutput": True,
            })
        elif command == "configurationDone":
            self.started.emit()

    def _send_breakpoints_then_configure(self):
        if self._breakpoints_sent:
            return
        self._breakpoints_sent = True
        for path, lines in self._breakpoints.items():
            self._client.send_request("setBreakpoints", {
                "source": {"path": path},
                "breakpoints": [{"line": ln} for ln in lines],
            })
        self._client.send_request("setExceptionBreakpoints", {"filters": []})
        self._client.send_request("configurationDone")

    # -- comandos de depuración ----------------------------------------- #
    def request(self, command, arguments=None, callback=None):
        if not self._client:
            return
        seq = self._client.send_request(command, arguments)
        if callback is not None and seq is not None:
            self._pending_callbacks[seq] = callback

    def continue_(self):
        self.request("continue", {"threadId": self._current_thread_id or 1})

    def step_over(self):
        self.request("next", {"threadId": self._current_thread_id or 1})

    def step_into(self):
        self.request("stepIn", {"threadId": self._current_thread_id or 1})

    def step_out(self):
        self.request("stepOut", {"threadId": self._current_thread_id or 1})

    def pause(self):
        self.request("pause", {"threadId": self._current_thread_id or 1})

    def stack_trace(self, callback):
        self.request(
            "stackTrace", {"threadId": self._current_thread_id or 1},
            callback=lambda body, ok: callback(body.get("stackFrames", []) if ok else []),
        )

    def scopes(self, frame_id, callback):
        self.request(
            "scopes", {"frameId": frame_id},
            callback=lambda body, ok: callback(body.get("scopes", []) if ok else []),
        )

    def variables(self, variables_reference, callback):
        self.request(
            "variables", {"variablesReference": variables_reference},
            callback=lambda body, ok: callback(body.get("variables", []) if ok else []),
        )

    def set_breakpoints_live(self, path, lines, callback=None):
        """Actualiza los breakpoints de UN archivo durante una sesión ya
        en marcha (p. ej. el usuario agregó/quitó uno con el programa
        pausado)."""
        self._breakpoints[path] = lines
        self.request(
            "setBreakpoints",
            {"source": {"path": path}, "breakpoints": [{"line": ln} for ln in lines]},
            callback=callback,
        )

    def stop(self):
        if self._client:
            try:
                self._client.send_request("disconnect", {"terminateDebuggee": True})
            except Exception:
                pass
            self._client.close()
            self._client = None
        if self._proc:
            try:
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None
