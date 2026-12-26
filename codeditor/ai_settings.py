"""Guarda, en las mismas preferencias persistentes que el tema/fuente
(`theme_manager._settings()`, vía QSettings), las claves de los
proveedores de IA gratuitos y la configuración de un proveedor
"personalizado" (por ejemplo un router unificado compatible con OpenAI
como FreeLLMAPI, corriendo en localhost u otro servidor propio).

Esto le da al usuario una forma de registrar sus claves **desde la
interfaz** (Configuración... → "Copiloto de IA"), sin tener que exportar
variables de entorno a mano cada vez que abre una terminal nueva."""
import os

from . import theme_manager

# slug interno -> nombre de la variable de entorno que usa free_llm.py
# para ese mismo proveedor (así una clave guardada aquí tiene exactamente
# el mismo efecto que exportarla a mano).
PROVIDER_ENV_VARS = {
    "openrouter": "OPENROUTER_API_KEY",
    "groq": "GROQ_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "hf": "HF_API_TOKEN",
}

# Etiquetas legibles para la interfaz, en el mismo orden que se prueban.
PROVIDER_LABELS = {
    "openrouter": "OpenRouter",
    "groq": "Groq",
    "gemini": "Google Gemini",
    "hf": "Hugging Face",
}


def _settings():
    return theme_manager._settings()


def load_provider_keys() -> dict:
    """{"openrouter": "clave-o-vacío", "groq": ..., "gemini": ..., "hf": ...}"""
    s = _settings()
    return {slug: (s.value(f"ai/{slug}_key", "") or "") for slug in PROVIDER_ENV_VARS}


def save_provider_keys(keys: dict):
    s = _settings()
    for slug in PROVIDER_ENV_VARS:
        s.setValue(f"ai/{slug}_key", (keys.get(slug) or "").strip())


def load_custom_provider() -> dict:
    """Proveedor "personalizado": cualquier endpoint compatible con el
    formato /chat/completions de OpenAI, con UNA sola clave — pensado
    para un router unificado como FreeLLMAPI (http://localhost:3001 o
    similar), pero sirve para cualquier otro endpoint compatible."""
    s = _settings()
    return {
        "label": s.value("ai/custom_label", "") or "",
        "base_url": s.value("ai/custom_base_url", "") or "",
        "api_key": s.value("ai/custom_api_key", "") or "",
        "model": s.value("ai/custom_model", "") or "",
    }


def save_custom_provider(label: str, base_url: str, api_key: str, model: str):
    s = _settings()
    s.setValue("ai/custom_label", (label or "").strip())
    s.setValue("ai/custom_base_url", (base_url or "").strip())
    s.setValue("ai/custom_api_key", (api_key or "").strip())
    s.setValue("ai/custom_model", (model or "").strip())


def apply_provider_keys_to_environment():
    """Vuelca en `os.environ` las claves de los 4 proveedores fijos
    guardadas desde la interfaz, para que `free_llm.py` (que solo mira
    variables de entorno para esos 4) las vea sin configuración adicional.
    Una clave guardada en la interfaz tiene prioridad sobre una ya
    exportada a mano en la terminal; si el campo está vacío en la
    interfaz, se deja intacta cualquier variable de entorno existente (así
    un usuario avanzado puede seguir usando solo variables de entorno, sin
    tocar nunca Configuración...). Se llama una vez al iniciar la ventana
    principal."""
    for slug, env_name in PROVIDER_ENV_VARS.items():
        value = load_provider_keys().get(slug)
        if value:
            os.environ[env_name] = value
