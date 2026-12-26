"""Copiloto de IA: "Explicar código" y "Corregir código", usando los
mismos proveedores de IA GRATUITOS de `free_llm.py` (OpenRouter, Groq,
Google Gemini o Hugging Face) que ya usan "Generar comentarios de código"
y el traductor de lenguaje natural a bash.

A diferencia de esas dos funciones, el copiloto NO tiene un modo offline
por reglas: explicar o corregir código arbitrario (en cualquier lenguaje)
es justamente lo que un modelo de lenguaje hace y unas reglas fijas no
pueden reemplazar razonablemente. Si no hay ninguna clave de IA gratuita
configurada, o si todas las llamadas fallan, las funciones de este módulo
devuelven un resultado con `ok=False` y un mensaje explicando qué hacer
(ver la sección "IA gratuita" del README)."""
import re

from . import free_llm

# Separa la explicación del código corregido en la respuesta del modelo.
# Se acepta con o sin tilde/mayúsculas, y con o sin ':' final, para ser
# tolerante a pequeñas variaciones de cómo responde el modelo.
_CODE_MARKER_RE = re.compile(
    r"CÓDIGO\s+CORREGIDO\s*:?|CODIGO\s+CORREGIDO\s*:?",
    re.IGNORECASE,
)
_FENCE_RE = re.compile(r"^```[a-zA-Z0-9_+-]*\n|\n```\s*$")


class CopilotResult:
    """Resultado uniforme para explain_code/fix_code, pensado para ser
    fácil de usar desde la GUI sin tener que inspeccionar tuplas."""

    def __init__(self, ok, text="", corrected_code=None, provider=None, error=None,
                 usage=None):
        self.ok = ok
        self.text = text
        self.corrected_code = corrected_code  # solo en fix_code, si se pudo extraer
        self.provider = provider
        self.error = error
        # Info de uso de tokens de la llamada (ver free_llm.ask_with_usage):
        # 'prompt_tokens'/'completion_tokens'/'total_tokens' (si el
        # proveedor los reportó) y 'max_tokens' (el límite pedido, siempre
        # presente). Vacío si no aplica (p. ej. ok=False).
        self.usage = usage or {}


_NO_PROVIDER_MESSAGE = (
    "El copiloto de IA necesita una clave gratuita configurada (variable de "
    "entorno OPENROUTER_API_KEY, GROQ_API_KEY, GEMINI_API_KEY o HF_API_TOKEN "
    "— ver la sección 'IA gratuita' del README). A diferencia del "
    "auto-formateador o 'Generar comentarios', esta función no tiene modo "
    "sin internet: explicar o corregir código es tarea de un modelo de IA."
)


def _strip_code_fence(text):
    """Quita un bloque ```lenguaje ... ``` alrededor del código, si el
    modelo lo puso (es común aunque se le pida no hacerlo)."""
    text = text.strip()
    if text.startswith("```"):
        text = _FENCE_RE.sub("", text)
    return text.strip()


def explain_code(code, filename=""):
    """Pide una explicación en español de qué hace `code` y qué problemas
    (si los hay) se le notan a simple vista. No modifica nada, solo
    explica — para eso está `fix_code`."""
    if not code or not code.strip():
        return CopilotResult(False, error="No hay código para explicar.")
    if not free_llm.has_any_provider_configured():
        return CopilotResult(False, error=_NO_PROVIDER_MESSAGE)

    text, provider, usage = free_llm.ask_with_usage(
        system_prompt=(
            "Eres un asistente de programación. Te paso un fragmento de "
            "código (puede ser de cualquier lenguaje) y debes explicar, en "
            "español, de forma clara y concisa (como máximo un párrafo "
            "corto de 3-6 líneas, o una lista de viñetas si el código tiene "
            "varias partes distintas): qué hace el código, y si notas algún "
            "error, caso borde sin cubrir o mala práctica evidente, "
            "menciónalo al final en una línea aparte que empiece con "
            "'Posible problema:'. No repitas el código completo en tu "
            "respuesta. Puedes usar Markdown simple si ayuda a la "
            "claridad: `nombres de variables o funciones` entre backticks, "
            "**negrita** para resaltar, y un bloque ```con el lenguaje``` "
            "solo si necesitas mostrar un fragmento corto (nunca el código "
            "completo)."
        ),
        user_content=(f"Archivo: {filename}\n\n{code}" if filename else code),
        max_tokens=500,
        timeout=20,
    )
    if not text:
        return CopilotResult(
            False,
            error="No se pudo contactar a ningún proveedor de IA gratuito "
                  "configurado (¿sin internet, o límite de uso agotado?).",
        )
    return CopilotResult(True, text=text.strip(), provider=provider, usage=usage)


def ask_question(code, filename, question):
    """Chat del copiloto, estilo asistente de código conversacional: el
    usuario puede pedir una explicación, hacer una pregunta general, O
    pedir que se edite/corrija/modifique el código seleccionado — todo en
    el mismo cuadro de texto, sin tener que usar un botón distinto para
    cada cosa.

    Si el pedido implica cambiar el código Y hay código de contexto, el
    modelo responde con el mismo formato de dos secciones que usa
    `fix_code` (EXPLICACIÓN / CÓDIGO CORREGIDO), y se extrae
    `corrected_code` igual que allí, para que la GUI pueda ofrecer
    'Aplicar cambios'. Si es solo una pregunta o no hay código de
    contexto, la respuesta queda como texto libre (`corrected_code` en
    None)."""
    if not question or not question.strip():
        return CopilotResult(False, error="Escribe un mensaje antes de enviarlo.")
    if not free_llm.has_any_provider_configured():
        return CopilotResult(False, error=_NO_PROVIDER_MESSAGE)

    has_code = bool(code and code.strip())
    if has_code:
        contexto = f"Archivo: {filename}\n\nCódigo actual:\n{code}\n\n"
        instrucciones_formato = (
            "El usuario puede pedirte una explicación, hacer una pregunta "
            "general, o pedir que edites, corrijas, refactorices o "
            "agregues algo al código de arriba.\n\n"
            "- Si lo que pide NO requiere cambiar el código (una "
            "explicación, una pregunta general, una opinión), responde "
            "SOLO en texto libre, en español, sin ninguna sección especial. "
            "Puedes usar Markdown simple si ayuda a la claridad: `nombres "
            "de variables o funciones` entre backticks, **negrita** para "
            "resaltar, y bloques ```con el lenguaje``` si necesitas "
            "mostrar un fragmento corto de código de ejemplo.\n"
            "- Si lo que pide SÍ implica modificar el código, responde "
            "SIEMPRE con EXACTAMENTE este formato, sin nada antes ni texto "
            "adicional fuera de estas dos secciones:\n\n"
            "EXPLICACIÓN:\n"
            "<en español, qué cambiaste y por qué>\n\n"
            "CÓDIGO CORREGIDO:\n"
            "<el código COMPLETO con el cambio ya aplicado, listo para "
            "reemplazar el original tal cual — no agregues explicaciones "
            "ni comentarios extra dentro de esta sección, ni la envuelvas "
            "en ```bloques de código```.>"
        )
    else:
        contexto = ""
        instrucciones_formato = (
            "No hay ningún código de contexto en este mensaje (el usuario "
            "no tiene ningún archivo abierto, o está vacío): responde su "
            "pregunta en texto libre, en español. Puedes usar Markdown "
            "simple si ayuda a la claridad: `código en línea` entre "
            "backticks, **negrita** para resaltar, y bloques ```con el "
            "lenguaje``` si necesitas mostrar un fragmento de código."
        )

    text, provider, usage = free_llm.ask_with_usage(
        system_prompt=(
            "Eres un asistente de programación conversacional integrado "
            "como chat dentro de un editor de código (como Claude Code, "
            "pero dentro del editor). " + instrucciones_formato
        ),
        user_content=f"{contexto}Mensaje del usuario: {question.strip()}",
        max_tokens=1800 if has_code else 700,
        timeout=25 if has_code else 20,
    )
    if not text:
        return CopilotResult(
            False,
            error="No se pudo contactar a ningún proveedor de IA gratuito "
                  "configurado (¿sin internet, o límite de uso agotado?).",
        )

    if not has_code:
        return CopilotResult(True, text=text.strip(), provider=provider, usage=usage)

    match = _CODE_MARKER_RE.search(text)
    if not match:
        # El modelo respondió en texto libre (no pidió editar nada, o no
        # siguió el formato): se muestra tal cual, sin intentar aplicar
        # ningún cambio.
        return CopilotResult(True, text=text.strip(), corrected_code=None, provider=provider,
                              usage=usage)

    explanation = text[:match.start()]
    explanation = re.sub(r"^EXPLICACIÓN\s*:?|^EXPLICACION\s*:?", "", explanation.strip(),
                          flags=re.IGNORECASE).strip()
    corrected = _strip_code_fence(text[match.end():])

    if not corrected:
        return CopilotResult(True, text=text.strip(), corrected_code=None, provider=provider,
                              usage=usage)

    return CopilotResult(
        True, text=explanation or text.strip(), corrected_code=corrected, provider=provider,
        usage=usage,
    )


def fix_code(code, filename=""):
    """Pide revisar `code` en busca de errores y proponer una versión
    corregida. Devuelve (además de la explicación) `corrected_code` con el
    código corregido completo si el modelo siguió el formato pedido y
    pudo extraerse; si no, `corrected_code` queda en None y solo se
    muestra la explicación en texto libre (mejor eso que aplicar un
    "arreglo" mal extraído)."""
    if not code or not code.strip():
        return CopilotResult(False, error="No hay código para corregir.")
    if not free_llm.has_any_provider_configured():
        return CopilotResult(False, error=_NO_PROVIDER_MESSAGE)

    text, provider, usage = free_llm.ask_with_usage(
        system_prompt=(
            "Eres un asistente de programación que revisa código (de "
            "cualquier lenguaje) en busca de errores: de sintaxis, de "
            "lógica, excepciones no manejadas, casos borde, etc. Responde "
            "SIEMPRE con EXACTAMENTE este formato, sin nada antes ni "
            "texto adicional fuera de estas dos secciones:\n\n"
            "EXPLICACIÓN:\n"
            "<en español, qué problemas encontraste y qué cambiaste; si no "
            "había ningún error, dilo explícitamente aquí>\n\n"
            "CÓDIGO CORREGIDO:\n"
            "<el código COMPLETO ya corregido, listo para reemplazar el "
            "original tal cual — si no había nada que corregir, repite el "
            "código original sin cambios. No agregues explicaciones ni "
            "comentarios extra dentro de esta sección, ni la envuelvas en "
            "```bloques de código```.>"
        ),
        user_content=(f"Archivo: {filename}\n\n{code}" if filename else code),
        max_tokens=1800,
        timeout=25,
    )
    if not text:
        return CopilotResult(
            False,
            error="No se pudo contactar a ningún proveedor de IA gratuito "
                  "configurado (¿sin internet, o límite de uso agotado?).",
        )

    match = _CODE_MARKER_RE.search(text)
    if not match:
        # El modelo no siguió el formato pedido: se muestra tal cual,
        # como explicación en texto libre, sin intentar aplicar nada.
        return CopilotResult(True, text=text.strip(), corrected_code=None, provider=provider,
                              usage=usage)

    explanation = text[:match.start()]
    explanation = re.sub(r"^EXPLICACIÓN\s*:?|^EXPLICACION\s*:?", "", explanation.strip(),
                          flags=re.IGNORECASE).strip()
    corrected = _strip_code_fence(text[match.end():])

    if not corrected:
        return CopilotResult(True, text=text.strip(), corrected_code=None, provider=provider,
                              usage=usage)

    return CopilotResult(
        True, text=explanation or text.strip(), corrected_code=corrected, provider=provider,
        usage=usage,
    )
