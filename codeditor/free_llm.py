"""Cliente para proveedores de IA GRATUITOS en la nube, con varios modelos
distintos, usado como motor opcional para "Generar comentarios de funciones"
y el traductor de lenguaje natural a bash.

Nunca requiere un servicio de pago. Todos los proveedores de la lista
PROVIDERS tienen un nivel gratuito real (sin tarjeta de crédito), y todos
exponen una API compatible con el formato "chat completions" de OpenAI, así
que un único cliente HTTP (con la librería estándar `urllib`, sin instalar
nada adicional) sirve para todos.

Para activarlo basta con exportar UNA de estas variables de entorno con una
clave gratuita de ese proveedor (si configuras varias, se van probando en
orden hasta que una responda):

    OPENROUTER_API_KEY  -> clave gratis en https://openrouter.ai/keys
                           (da acceso a decenas de modelos marcados ":free",
                           de distintas familias: Llama, Gemini, Mistral,
                           Qwen, DeepSeek, etc. — "modelos de IA gratis que
                           están en la web", todos bajo una sola clave)
    GROQ_API_KEY        -> clave gratis en https://console.groq.com/keys
                           (muy rápido, varios modelos Llama)
    GEMINI_API_KEY      -> clave gratis en https://aistudio.google.com/apikey
                           (nivel gratuito de Google AI Studio)
    HF_API_TOKEN        -> token gratis en https://huggingface.co/settings/tokens
                           (Hugging Face Inference Providers)

Si no hay ninguna clave configurada, o si todas las llamadas fallan (sin
internet, modelo caído, límite de uso agotado, etc.), `ask()` devuelve
(None, None) y quien lo llama debe usar su alternativa sin IA (reglas
offline) — nunca se lanza una excepción hacia el llamador."""

import json
import os
import time
import urllib.error
import urllib.request

from . import ai_settings

# Cuánto tiempo (en segundos) se recuerda que un modelo/proveedor se quedó
# sin cuota gratuita, antes de volver a intentarlo (un límite de uso suele
# renovarse solo, así que después de este tiempo se reintenta por si ya se
# liberó). Mientras tanto, las peticiones saltan derecho al siguiente
# modelo configurado, en vez de perder tiempo reintentando uno que ya se
# sabe que va a fallar.
_QUOTA_COOLDOWN_SECONDS = 600

# Memoria de PROCESO (se olvida si se reinicia Tyrannus) de qué modelos se
# quedaron sin cuota recientemente: (nombre_proveedor, modelo) -> epoch en
# el que se les vuelve a dar una oportunidad.
_exhausted_until = {}

# Cada proveedor: nombre visible, variable de entorno con la clave, URL del
# endpoint compatible con OpenAI, y una lista de modelos gratuitos a probar
# en orden (si el primero falla o no existe ya, se intenta el siguiente).
PROVIDERS = [
    {
        "name": "OpenRouter",
        "env": "OPENROUTER_API_KEY",
        "base_url": "https://openrouter.ai/api/v1/chat/completions",
        "models": [
            "meta-llama/llama-3.1-8b-instruct:free",
            "google/gemini-2.0-flash-exp:free",
            "mistralai/mistral-7b-instruct:free",
            "qwen/qwen-2.5-7b-instruct:free",
        ],
    },
    {
        "name": "Groq",
        "env": "GROQ_API_KEY",
        "base_url": "https://api.groq.com/openai/v1/chat/completions",
        "models": ["llama-3.1-8b-instant", "llama-3.3-70b-versatile"],
    },
    {
        "name": "Google Gemini",
        "env": "GEMINI_API_KEY",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "models": ["gemini-2.0-flash", "gemini-1.5-flash"],
    },
    {
        "name": "Hugging Face",
        "env": "HF_API_TOKEN",
        "base_url": "https://router.huggingface.co/v1/chat/completions",
        "models": ["meta-llama/Llama-3.1-8B-Instruct", "Qwen/Qwen2.5-7B-Instruct"],
    },
]


def _call_chat_completions_raw(base_url, api_key, model, system_prompt, user_content,
                                max_tokens, timeout):
    """Hace una llamada HTTP cruda (sin librerías externas) a un endpoint
    compatible con /chat/completions de OpenAI y devuelve el dict JSON
    COMPLETO de la respuesta (no solo el texto), para que quien llame
    pueda además leer el campo opcional 'usage' (tokens consumidos) que
    reportan casi todos los endpoints compatibles con OpenAI. Lanza una
    excepción si algo sale mal; el llamador decide qué hacer con eso."""
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": user_content})

    payload = json.dumps({
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.3,
    }).encode("utf-8")

    request = urllib.request.Request(
        base_url,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _extract_message(data):
    """Saca el texto de la respuesta de un dict de /chat/completions. Si
    no vino 'choices' (algunos routers responden así, con HTTP 200, para
    avisar que un modelo se quedó sin cuota/créditos gratuitos, en vez de
    usar un código de error HTTP), levanta una excepción con el mensaje
    de error que haya reportado el proveedor, para que _is_quota_error()
    pueda reconocerlo igual que un 429."""
    choices = data.get("choices")
    if not choices:
        error_obj = data.get("error")
        if isinstance(error_obj, dict):
            mensaje = error_obj.get("message") or error_obj.get("type") or ""
        elif isinstance(error_obj, str):
            mensaje = error_obj
        else:
            mensaje = ""
        raise RuntimeError(mensaje or "El proveedor respondió sin contenido ('choices' vacío).")
    return choices[0]["message"]["content"].strip()


def _call_chat_completions(base_url, api_key, model, system_prompt, user_content,
                            max_tokens, timeout):
    """Hace una llamada HTTP cruda (sin librerías externas) a un endpoint
    compatible con /chat/completions de OpenAI. Lanza una excepción si algo
    sale mal; el llamador decide qué hacer con eso."""
    data = _call_chat_completions_raw(
        base_url, api_key, model, system_prompt, user_content, max_tokens, timeout,
    )
    return _extract_message(data)


def _call_chat_completions_with_usage(base_url, api_key, model, system_prompt,
                                       user_content, max_tokens, timeout):
    """Como _call_chat_completions(), pero además devuelve el dict 'usage'
    (prompt_tokens/completion_tokens/total_tokens) que el endpoint haya
    reportado, o {} si no vino en la respuesta."""
    data = _call_chat_completions_raw(
        base_url, api_key, model, system_prompt, user_content, max_tokens, timeout,
    )
    text = _extract_message(data)
    usage = data.get("usage") or {}
    return text, usage


def normalize_chat_completions_url(url):
    """Admite que en 'URL del endpoint' el usuario escriba solo la
    dirección BASE de su router (p. ej. 'http://localhost:3001'), sin el
    sufijo exacto '/v1/chat/completions' que pide el formato de OpenAI:
    si la URL no termina ya en eso, se lo completa (anteponiendo '/v1' si
    hace falta), igual que hacen la mayoría de los clientes compatibles
    con OpenAI. Si el usuario SÍ escribió la URL completa, se deja tal
    cual."""
    url = (url or "").strip().rstrip("/")
    if not url or url.endswith("/chat/completions"):
        return url
    if url.endswith("/v1"):
        return url + "/chat/completions"
    return url + "/v1/chat/completions"


def _custom_provider_entry():
    """Si el usuario configuró, desde Configuración..., un proveedor
    "personalizado" (un endpoint compatible con /chat/completions de
    OpenAI con una sola clave — p. ej. un router unificado como
    FreeLLMAPI corriendo en localhost), lo arma como una entrada más de
    proveedor. Devuelve None si no está configurado (falta URL o clave)."""
    custom = ai_settings.load_custom_provider()
    if not custom.get("base_url") or not custom.get("api_key"):
        return None
    return {
        "name": custom.get("label") or "Personalizado",
        "base_url": normalize_chat_completions_url(custom["base_url"]),
        "api_key_literal": custom["api_key"],
        "models": parse_model_list(custom.get("model")),
    }


def parse_model_list(raw_models):
    """'modelo-a, modelo-b,, modelo-c' -> ['modelo-a', 'modelo-b', 'modelo-c']
    (se ignoran espacios y entradas vacías); si no queda ninguno, usa
    ['auto'] como valor por defecto razonable para la mayoría de routers
    unificados compatibles con OpenAI."""
    models = [m.strip() for m in (raw_models or "").split(",") if m.strip()]
    return models or ["auto"]


def _all_providers():
    """Los 4 proveedores fijos, más el "personalizado" primero si está
    configurado (se asume que si el usuario se tomó el trabajo de
    configurarlo a mano, es el que quiere usar)."""
    custom = _custom_provider_entry()
    return ([custom] if custom else []) + PROVIDERS


def has_any_provider_configured():
    """True si el usuario configuró al menos una clave gratuita (de los 4
    proveedores fijos, vía variable de entorno o guardada desde
    Configuración..., o del proveedor personalizado)."""
    return any(
        provider.get("api_key_literal") or os.environ.get(provider.get("env", ""))
        for provider in _all_providers()
    )


def _is_quota_error(exc):
    """True si `exc` indica que el modelo/proveedor se quedó sin cuota o
    presupuesto gratuito (límite de uso, créditos agotados, demasiadas
    peticiones) en vez de un error de otro tipo (de red, de formato, el
    modelo no existe, etc.). Solo en ese caso tiene sentido "recordar"
    que este modelo está agotado y saltar derecho al siguiente en la
    próxima petición, en vez de reintentar uno que se sabe que va a
    fallar igual."""
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in (402, 429):
            return True
        try:
            texto = exc.read().decode("utf-8", errors="replace").lower()
        except Exception:
            texto = ""
    else:
        texto = str(exc).lower()
    palabras_clave = (
        "quota", "insufficient_quota", "rate limit", "rate_limit",
        "too many requests", "limit exceeded", "límite", "limite",
        "credits", "créditos", "creditos", "out of credits", "sin cuota",
        "resource_exhausted",
    )
    return any(palabra in texto for palabra in palabras_clave)


def _mark_exhausted(provider_name, model):
    """Recuerda que (proveedor, modelo) se quedó sin cuota, por
    _QUOTA_COOLDOWN_SECONDS segundos."""
    _exhausted_until[(provider_name, model)] = time.time() + _QUOTA_COOLDOWN_SECONDS


def _is_in_cooldown(provider_name, model):
    until = _exhausted_until.get((provider_name, model))
    return until is not None and time.time() < until


def _candidate_models():
    """Arma, en orden de prioridad, cada (proveedor, api_key, modelo)
    configurado y con clave disponible: primero los que NO se quedaron
    sin cuota recientemente, y solo si TODOS están "en reposo" por haberse
    agotado hace poco, se intenta con ellos de todas formas (mejor eso
    que no responder nada, por si el límite ya se liberó)."""
    todos = []
    for provider in _all_providers():
        api_key = provider.get("api_key_literal") or os.environ.get(provider.get("env", ""))
        if not api_key:
            continue
        for model in provider["models"]:
            todos.append((provider, api_key, model))

    disponibles = [c for c in todos if not _is_in_cooldown(c[0]["name"], c[2])]
    return disponibles or todos


def ask(system_prompt, user_content, max_tokens=200, timeout=12):
    """Prueba, en orden, cada modelo configurado (de cada proveedor) hasta
    que uno responda con éxito. Si un modelo falla por quedarse sin cuota
    gratuita, se recuerda por un rato (ver _mark_exhausted) para que las
    próximas peticiones cambien automáticamente al siguiente modelo sin
    perder tiempo reintentando el agotado.

    Devuelve (texto, "Proveedor (modelo)") si algo respondió, o (None, None)
    si no hay ninguna clave configurada o todas las llamadas fallaron."""
    for provider, api_key, model in _candidate_models():
        try:
            text = _call_chat_completions(
                provider["base_url"], api_key, model,
                system_prompt, user_content, max_tokens, timeout,
            )
        except Exception as exc:
            if _is_quota_error(exc):
                _mark_exhausted(provider["name"], model)
            continue
        if text:
            return text, f'{provider["name"]} ({model})'
    return None, None


def ask_with_usage(system_prompt, user_content, max_tokens=200, timeout=12):
    """Igual que ask(), pero pensado para la GUI del Copiloto: además del
    texto y el "Proveedor (modelo)" que respondió, devuelve un dict con
    información de uso de tokens de esa llamada:
      - 'prompt_tokens', 'completion_tokens', 'total_tokens': si el
        proveedor los reportó en su campo 'usage' (la mayoría de los
        compatibles con OpenAI lo hacen); si no, esas claves faltan.
      - 'max_tokens': el límite de tokens de respuesta pedido en ESTA
        llamada (siempre se sabe, se haya reportado 'usage' o no), útil
        como el "disponible" para una barra de progreso de gasto.

    Igual que ask(), si un modelo se queda sin cuota se recuerda por un
    rato para que la próxima petición salte directo al siguiente modelo
    configurado.

    Devuelve (texto, "Proveedor (modelo)", info_de_uso), o
    (None, None, {}) si no hay ninguna clave configurada o todas las
    llamadas fallaron."""
    for provider, api_key, model in _candidate_models():
        try:
            text, usage = _call_chat_completions_with_usage(
                provider["base_url"], api_key, model,
                system_prompt, user_content, max_tokens, timeout,
            )
        except Exception as exc:
            if _is_quota_error(exc):
                _mark_exhausted(provider["name"], model)
            continue
        if text:
            info = dict(usage or {})
            info["max_tokens"] = max_tokens
            return text, f'{provider["name"]} ({model})', info
    return None, None, {}


def test_endpoint(base_url, api_key, model, timeout=10):
    """Prueba directa de un endpoint compatible con OpenAI (pensado para
    el botón "Probar conexión" del diálogo de Configuración, antes de
    guardar nada): hace UNA llamada mínima y devuelve (True, texto) si
    respondió, o (False, mensaje_de_error) si no."""
    if not base_url or not api_key:
        return False, "Falta la URL del endpoint o la clave de API."
    try:
        text = _call_chat_completions(
            normalize_chat_completions_url(base_url), api_key, model or "auto",
            system_prompt="Responde solo con la palabra OK.",
            user_content="Prueba de conexión.",
            max_tokens=5, timeout=timeout,
        )
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        return False, f"HTTP {exc.code}: {body or exc.reason}"
    except Exception as exc:
        return False, str(exc)
    if not text:
        return False, "El endpoint respondió, pero sin contenido."
    return True, text


def _models_endpoint_from_chat_url(base_url):
    """Deriva la URL del endpoint '/models' (estándar en las APIs
    compatibles con OpenAI, para LISTAR los modelos disponibles) a partir
    de la URL de '/chat/completions' que ya se le pide al usuario:
    '.../v1/chat/completions' -> '.../v1/models'. Si no encuentra ese
    sufijo exacto, simplemente agrega '/models' al final."""
    url = base_url.rstrip("/")
    if url.endswith("/chat/completions"):
        return url[: -len("/chat/completions")] + "/models"
    return url + "/models"


def list_available_models(base_url, api_key, timeout=10):
    """Consulta el endpoint '/models' del router (lo que hay detrás del
    botón "Obtener modelos disponibles" de Configuración..., para no tener
    que escribir cada identificador a mano): devuelve (True,
    [identificadores ordenados]) si respondió con el formato esperado
    (un dict con una lista 'data', cada una con su 'id' — el formato
    estándar de /v1/models en las APIs compatibles con OpenAI), o
    (False, mensaje_de_error) si no (incluido si el router no implementa
    ese endpoint: en ese caso el usuario puede seguir agregando modelos a
    mano, como antes)."""
    if not base_url or not api_key:
        return False, "Falta la URL del endpoint o la clave de API."

    models_url = _models_endpoint_from_chat_url(normalize_chat_completions_url(base_url))
    request = urllib.request.Request(
        models_url,
        method="GET",
        headers={"Authorization": f"Bearer {api_key}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw_body = response.read()
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        return False, f"HTTP {exc.code}: {body or exc.reason}"
    except Exception as exc:
        return False, str(exc)

    try:
        data = json.loads(raw_body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return False, (
            f"El endpoint ({models_url}) no respondió con JSON — ¿la URL es "
            "correcta? Revisa que apunte de verdad a la API (y no, por "
            "ejemplo, a la página web del router)."
        )

    entries = data.get("data") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        return False, "El endpoint respondió, pero no en el formato esperado (sin una lista 'data')."

    ids = sorted({
        entry.get("id") for entry in entries
        if isinstance(entry, dict) and entry.get("id")
    })
    if not ids:
        return False, "El endpoint respondió, pero no reportó ningún modelo disponible."
    return True, ids


def test_endpoint_models(base_url, api_key, raw_models, timeout=10):
    """Como test_endpoint(), pero recibe uno o varios modelos separados
    por coma (lo que el usuario escribió en el campo "Modelo(s)") y los
    prueba en orden hasta que uno responda. Devuelve (ok, mensaje,
    modelo_que_respondió_o_el_último_probado)."""
    models = parse_model_list(raw_models)
    last_message = "Sin modelos para probar."
    for model in models:
        ok, message = test_endpoint(base_url, api_key, model, timeout=timeout)
        if ok:
            return True, message, model
        last_message = message
    return False, last_message, models[-1]
