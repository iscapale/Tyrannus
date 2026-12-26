"""
Traductor de instrucciones en lenguaje natural (español o inglés) a comandos
de terminal Linux.

Funciona en dos niveles:
1. Reglas offline (siempre disponibles, no requieren internet): cubren las
   tareas más comunes de administración Linux / pentesting básico.
2. Si el usuario configura la clave de alguno de los proveedores de IA
   GRATUITOS de `free_llm.py` (OpenRouter, Groq, Google Gemini o Hugging
   Face), se usa esa IA para traducir cualquier instrucción con mayor
   precisión. Si no hay ninguna clave configurada o falla la conexión, se
   usa automáticamente el resultado de las reglas offline. Nunca se usa un
   servicio de pago.
"""
import re

from . import free_llm

# Cada regla: (patrón regex, función que arma el comando a partir de los grupos)
_RULES = [
    (r"lista(r)?\s+(los\s+)?archivos|list\s+files", lambda m: "ls -la"),
    (r"espacio\s+en\s+disco|disk\s+usage|espacio\s+disponible",
        lambda m: "df -h"),
    (r"uso\s+de\s+memoria|memory\s+usage|cu[aá]nta\s+ram",
        lambda m: "free -h"),
    (r"procesos?\s+(corriendo|activos)|running\s+processes|lista(r)?\s+procesos",
        lambda m: "ps aux"),
    (r"matar\s+(el\s+)?proceso\s+(?P<pid>\d+)|kill\s+process\s+(?P<pid2>\d+)",
        lambda m: f"kill -9 {m.group('pid') or m.group('pid2')}"),
    (r"busca(r)?\s+(el\s+)?archivo(s)?\s+(llamado\s+|que\s+se\s+llame\s+)?(?P<name>[\w\.\-\*]+)",
        lambda m: f"find / -iname '{m.group('name')}' 2>/dev/null"),
    (r"busca(r)?\s+(el\s+)?texto\s+['\"]?(?P<text>[^'\"]+)['\"]?\s+en\s+(?P<path>\S+)",
        lambda m: f"grep -rn '{m.group('text')}' {m.group('path')}"),
    (r"crea(r)?\s+(una\s+)?carpeta\s+(llamada\s+)?(?P<name>\S+)",
        lambda m: f"mkdir -p {m.group('name')}"),
    (r"crea(r)?\s+(un\s+)?archivo\s+(llamado\s+)?(?P<name>\S+)",
        lambda m: f"touch {m.group('name')}"),
    (r"borra(r)?\s+(la\s+)?carpeta\s+(?P<name>\S+)",
        lambda m: f"rm -rf {m.group('name')}"),
    (r"borra(r)?\s+(el\s+)?archivo\s+(?P<name>\S+)",
        lambda m: f"rm {m.group('name')}"),
    (r"permisos?\s+de\s+ejecuci[oó]n\s+(a|para)?\s*(?P<name>\S+)",
        lambda m: f"chmod +x {m.group('name')}"),
    (r"cambia(r)?\s+(el\s+)?due[ñn]o\s+de\s+(?P<name>\S+)\s+a\s+(?P<owner>\S+)",
        lambda m: f"sudo chown {m.group('owner')} {m.group('name')}"),
    (r"instala(r)?\s+(?P<pkg>[\w\-]+)",
        lambda m: f"sudo apt install -y {m.group('pkg')}"),
    (r"actualiza(r)?\s+(el\s+)?sistema|update\s+(the\s+)?system",
        lambda m: "sudo apt update && sudo apt full-upgrade -y"),
    (r"comprim(ir|e)\s+(la\s+)?carpeta\s+(?P<name>\S+)",
        lambda m: f"tar -czvf {m.group('name').rstrip('/')}.tar.gz {m.group('name')}"),
    (r"descomprim(ir|e)\s+(el\s+)?archivo\s+(?P<name>\S+)",
        lambda m: f"tar -xzvf {m.group('name')}"),
    (r"descarga(r)?\s+(el\s+archivo\s+de\s+)?(?P<url>https?://\S+)",
        lambda m: f"wget {m.group('url')}"),
    (r"(ver|mostrar)\s+(mi\s+)?(direcci[oó]n\s+)?ip",
        lambda m: "ip a"),
    (r"(hac(er|e)|haz)\s+ping\s+a\s+(?P<host>\S+)",
        lambda m: f"ping -c 4 {m.group('host')}"),
    (r"escanea(r)?\s+(el\s+)?puertos?\s+de\s+(?P<host>\S+)|scan\s+ports?\s+(of\s+)?(?P<host2>\S+)",
        lambda m: f"nmap -sV {m.group('host') or m.group('host2')}"),
    (r"conect(ar|a)(me)?\s+(por\s+ssh\s+)?a\s+(?P<host>\S+)",
        lambda m: f"ssh {m.group('host')}"),
    (r"clona(r)?\s+(el\s+)?repo(sitorio)?\s+(?P<url>\S+)",
        lambda m: f"git clone {m.group('url')}"),
    (r"ver\s+(el\s+)?historial\s+de\s+comandos|command\s+history",
        lambda m: "history"),
    (r"qui[eé]n\s+soy|who\s+am\s+i",
        lambda m: "whoami"),
    (r"ver\s+(los\s+)?usuarios\s+(conectados|logueados)",
        lambda m: "who"),
    (r"reinicia(r)?\s+(el\s+)?servicio\s+(?P<svc>\S+)",
        lambda m: f"sudo systemctl restart {m.group('svc')}"),
    (r"estado\s+del\s+servicio\s+(?P<svc>\S+)",
        lambda m: f"systemctl status {m.group('svc')}"),
]


def _rule_based_translate(instruction: str):
    text = instruction.strip().lower()
    for pattern, builder in _RULES:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            try:
                return builder(match)
            except Exception:
                continue
    return None


def _ai_translate(instruction: str):
    """Prueba los proveedores de IA gratuitos definidos en free_llm.py.
    Devuelve None si no hay ninguna clave configurada o si fallan todas las
    llamadas, para que el llamador use el resultado offline (por reglas)
    como respaldo."""
    if not free_llm.has_any_provider_configured():
        return None
    text, _source = free_llm.ask(
        system_prompt=(
            "Traduces instrucciones en lenguaje natural a UN SOLO comando "
            "de terminal Linux (bash). Responde ÚNICAMENTE con el comando, "
            "sin explicación, sin markdown, sin comillas envolventes."
        ),
        user_content=instruction,
        max_tokens=200,
    )
    return text.strip() if text else None


def translate(instruction: str):
    """Devuelve una tupla (comando, fuente) donde fuente es 'ia' o 'reglas',
    o (None, None) si no se pudo traducir nada."""
    if not instruction or not instruction.strip():
        return None, None

    ai_result = _ai_translate(instruction)
    if ai_result:
        return ai_result, "ia"

    rule_result = _rule_based_translate(instruction)
    if rule_result:
        return rule_result, "reglas"

    return None, None
