"""Resolver qué binario de Python usar para lanzar un subproceso real
(debugpy, pip install...), en vez del propio proceso de Tyrannus.

En uso normal (``python3 main.py``), ``sys.executable`` ES un Python
real y sirve tal cual. Pero en la build portable (PyInstaller, ver
Tyrannus.spec / build_portable.sh), ``sys.executable`` apunta al propio
binario de Tyrannus — no a un Python real — así que usarlo para, por
ejemplo, depurar un script (``python -m debugpy ...``) o instalar
paquetes (``python -m pip install ...``) terminaría relanzando el
editor en vez de hacer lo que se pidió. Esta función centraliza el
mismo criterio para todos los lugares del editor que necesitan un
Python "de verdad" del sistema."""
import shutil
import sys


def system_python_bin():
    """Devuelve el Python a usar: el propio intérprete si NO estamos
    "congelados" (PyInstaller), o el primer python3/python real que
    encuentre en el PATH del sistema si sí lo estamos."""
    if not getattr(sys, "frozen", False) and sys.executable:
        return sys.executable
    return shutil.which("python3") or shutil.which("python") or "python3"
