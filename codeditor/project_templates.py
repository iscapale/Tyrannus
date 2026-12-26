"""Plantillas de proyecto (scaffolding): generan la estructura inicial de
un proyecto nuevo (Flask, Django, FastAPI, Node+Express, React+Vite, CLI
de Python, notebook de ciencia de datos) dentro de una carpeta — sin red
y sin necesitar que el framework ya esté instalado (el requirements.txt
o package.json generado dice qué instalar después).

Se usa string.Template ($nombre) en vez de f-strings para el contenido de
los archivos generados, porque varias plantillas (Django, React/JSX,
Express) necesitan escribir literalmente llaves { } de Python/JS/JSX, y
así no hay que duplicarlas a mano ({{ }}) para escapar un f-string."""
import json
import os
from string import Template


class TemplateExistsError(Exception):
    pass


TEMPLATES = {}  # id -> {"label": str, "generate": callable(root, name)}


def register(template_id, label):
    def decorator(func):
        TEMPLATES[template_id] = {"label": label, "generate": func}
        return func
    return decorator


def template_choices():
    """Lista de (id, etiqueta) en un orden estable, para mostrar en un
    combo/lista de la UI."""
    return [(tid, info["label"]) for tid, info in TEMPLATES.items()]


def generate_project(template_id, root, project_name):
    """Genera los archivos de la plantilla `template_id` dentro de
    `root` (debe existir y estar vacía, o no existir todavía — se crea).
    Lanza TemplateExistsError si la carpeta ya tiene archivos adentro,
    para no pisar nada por accidente."""
    if template_id not in TEMPLATES:
        raise ValueError(f"Plantilla desconocida: {template_id!r}")
    os.makedirs(root, exist_ok=True)
    if os.listdir(root):
        raise TemplateExistsError(f"La carpeta '{root}' ya tiene archivos — elegí una vacía.")
    TEMPLATES[template_id]["generate"](root, project_name)


def _write(root, relpath, content):
    full = os.path.join(root, relpath)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as fh:
        fh.write(content)


def _slug(name):
    return name.lower().replace(" ", "-")


def _module_name(name):
    return name.lower().replace(" ", "_").replace("-", "_")


# --------------------------------------------------------------- Flask --- #
_FLASK_APP = Template('''"""$name — aplicación Flask mínima."""
from flask import Flask, render_template

app = Flask(__name__)


@app.route("/")
def index():
    return render_template("index.html", title="$name")


if __name__ == "__main__":
    app.run(debug=True)
''')

_FLASK_INDEX_HTML = Template('''<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="utf-8">
    <title>$name</title>
    <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
</head>
<body>
    <h1>¡$name está funcionando!</h1>
    <p>Editá <code>app.py</code> para empezar.</p>
</body>
</html>
''')


@register("flask", "Flask (API/web)")
def _generate_flask(root, name):
    _write(root, "app.py", _FLASK_APP.substitute(name=name))
    _write(root, "templates/index.html", _FLASK_INDEX_HTML.substitute(name=name))
    _write(root, "static/style.css", "body { font-family: sans-serif; margin: 2rem; }\n")
    _write(root, "requirements.txt", "Flask>=3.0\n")
    _write(root, "README.md", Template(
        "# $name\n\nProyecto Flask generado por Tyrannus.\n\n"
        "## Cómo correrlo\n\n```bash\npip install -r requirements.txt\npython app.py\n```\n"
    ).substitute(name=name))


# -------------------------------------------------------------- Django --- #
_DJANGO_MANAGE = Template('''#!/usr/bin/env python
"""Utilidad de línea de comandos de Django para $name."""
import os
import sys


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "$project.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "No se pudo importar Django. ¿Está instalado y disponible en tu "
            "PYTHONPATH? ¿Olvidaste activar un entorno virtual? "
            "Instalalo con: pip install django"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
''')

_DJANGO_SETTINGS = Template('''"""Configuración de Django para $name."""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = "cambia-esta-clave-antes-de-produccion"
DEBUG = True
ALLOWED_HOSTS = []

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "$project.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "$project.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

LANGUAGE_CODE = "es"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
''')

_DJANGO_URLS = Template('''"""URLs raíz de $name."""
from django.contrib import admin
from django.urls import path
from django.http import HttpResponse


def index(request):
    return HttpResponse("<h1>¡$name está funcionando!</h1>")


urlpatterns = [
    path("admin/", admin.site.urls),
    path("", index),
]
''')

_DJANGO_WSGI = Template('''"""Configuración WSGI para $name."""
import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "$project.settings")
application = get_wsgi_application()
''')

_DJANGO_ASGI = Template('''"""Configuración ASGI para $name."""
import os
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "$project.settings")
application = get_asgi_application()
''')


@register("django", "Django (web)")
def _generate_django(root, name):
    project = _module_name(name)
    _write(root, "manage.py", _DJANGO_MANAGE.substitute(name=name, project=project))
    _write(root, f"{project}/__init__.py", "")
    _write(root, f"{project}/settings.py", _DJANGO_SETTINGS.substitute(name=name, project=project))
    _write(root, f"{project}/urls.py", _DJANGO_URLS.substitute(name=name))
    _write(root, f"{project}/wsgi.py", _DJANGO_WSGI.substitute(name=name, project=project))
    _write(root, f"{project}/asgi.py", _DJANGO_ASGI.substitute(name=name, project=project))
    _write(root, "requirements.txt", "Django>=5.0\n")
    _write(root, "README.md", Template(
        "# $name\n\nProyecto Django generado por Tyrannus.\n\n"
        "## Cómo correrlo\n\n```bash\n"
        "pip install -r requirements.txt\n"
        "python manage.py migrate\n"
        "python manage.py runserver\n```\n"
    ).substitute(name=name))


# ------------------------------------------------------------- FastAPI --- #
_FASTAPI_MAIN = Template('''"""$name — API mínima con FastAPI."""
from fastapi import FastAPI

app = FastAPI(title="$name")


@app.get("/")
def read_root():
    return {"mensaje": "¡$name está funcionando!"}
''')


@register("fastapi", "FastAPI (API REST)")
def _generate_fastapi(root, name):
    _write(root, "main.py", _FASTAPI_MAIN.substitute(name=name))
    _write(root, "requirements.txt", "fastapi>=0.110\nuvicorn[standard]>=0.29\n")
    _write(root, "README.md", Template(
        "# $name\n\nAPI generada por Tyrannus con FastAPI.\n\n"
        "## Cómo correrla\n\n```bash\n"
        "pip install -r requirements.txt\nuvicorn main:app --reload\n```\n"
    ).substitute(name=name))


# ------------------------------------------------------ Node + Express --- #
_EXPRESS_INDEX_JS = Template('''const express = require('express');
const app = express();
const PORT = process.env.PORT || 3000;

app.get('/', (req, res) => {
    res.send('¡$name está funcionando!');
});

app.listen(PORT, () => {
    console.log(`Servidor escuchando en http://localhost:$${PORT}`);
});
''')


@register("express", "Node.js + Express (API/web)")
def _generate_express(root, name):
    package_json = {
        "name": _slug(name),
        "version": "1.0.0",
        "description": f"{name} — generado por Tyrannus",
        "main": "index.js",
        "scripts": {"start": "node index.js", "dev": "node --watch index.js"},
        "dependencies": {"express": "^4.19.0"},
    }
    _write(root, "package.json", json.dumps(package_json, indent=2, ensure_ascii=False) + "\n")
    _write(root, "index.js", _EXPRESS_INDEX_JS.substitute(name=name))
    _write(root, "README.md", Template(
        "# $name\n\nProyecto Node.js + Express generado por Tyrannus.\n\n"
        "## Cómo correrlo\n\n```bash\nnpm install\nnpm start\n```\n"
    ).substitute(name=name))


# -------------------------------------------------------- React + Vite --- #
_REACT_INDEX_HTML = Template('''<!doctype html>
<html lang="es">
  <head>
    <meta charset="UTF-8" />
    <title>$name</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.jsx"></script>
  </body>
</html>
''')

_REACT_VITE_CONFIG = """import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
})
"""

_REACT_MAIN_JSX = """import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
"""

_REACT_APP_JSX = Template('''function App() {
  return (
    <div style={{ fontFamily: 'sans-serif', margin: '2rem' }}>
      <h1>¡$name está funcionando!</h1>
      <p>Editá <code>src/App.jsx</code> para empezar.</p>
    </div>
  )
}

export default App
''')


@register("react", "React (Vite, frontend)")
def _generate_react(root, name):
    package_json = {
        "name": _slug(name),
        "version": "0.0.1",
        "private": True,
        "type": "module",
        "scripts": {"dev": "vite", "build": "vite build", "preview": "vite preview"},
        "dependencies": {"react": "^18.2.0", "react-dom": "^18.2.0"},
        "devDependencies": {"@vitejs/plugin-react": "^4.2.0", "vite": "^5.1.0"},
    }
    _write(root, "package.json", json.dumps(package_json, indent=2, ensure_ascii=False) + "\n")
    _write(root, "index.html", _REACT_INDEX_HTML.substitute(name=name))
    _write(root, "vite.config.js", _REACT_VITE_CONFIG)
    _write(root, "src/main.jsx", _REACT_MAIN_JSX)
    _write(root, "src/App.jsx", _REACT_APP_JSX.substitute(name=name))
    _write(root, "README.md", Template(
        "# $name\n\nProyecto React + Vite generado por Tyrannus.\n\n"
        "## Cómo correrlo\n\n```bash\nnpm install\nnpm run dev\n```\n"
    ).substitute(name=name))


# --------------------------------------------------------- CLI Python --- #
_PYTHON_CLI = Template('''"""Línea de comandos de $name."""
import argparse


def build_parser():
    parser = argparse.ArgumentParser(prog="$project", description="$name")
    parser.add_argument("nombre", nargs="?", default="Mundo", help="A quién saludar")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    print(f"¡Hola, {args.nombre}! Esto es $name.")


if __name__ == "__main__":
    main()
''')


@register("python_cli", "CLI de Python (argparse)")
def _generate_python_cli(root, name):
    project = _module_name(name)
    _write(root, f"{project}/__init__.py", "")
    _write(root, f"{project}/cli.py", _PYTHON_CLI.substitute(name=name, project=project))
    _write(root, "requirements.txt", "# Sin dependencias externas todavía\n")
    _write(root, "README.md", Template(
        "# $name\n\nCLI generada por Tyrannus.\n\n"
        "## Cómo correrla\n\n```bash\npython -m $project.cli tu_nombre\n```\n"
    ).substitute(name=name, project=project))


# ------------------------------------------------------- Data science --- #
@register("datascience", "Ciencia de datos (notebook + pandas)")
def _generate_datascience(root, name):
    notebook = {
        "cells": [
            {
                "cell_type": "markdown",
                "metadata": {},
                "source": [f"# {name}\n", "\n", "Notebook inicial generado por Tyrannus.\n"],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "import pandas as pd\n",
                    "import numpy as np\n",
                    "import matplotlib.pyplot as plt\n",
                    "\n",
                    "%matplotlib inline\n",
                ],
            },
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": [
                    "# Cargá acá tu dataset, por ejemplo:\n",
                    "# df = pd.read_csv('datos.csv')\n",
                    "# df.head()\n",
                ],
            },
        ],
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }
    _write(root, "analisis.ipynb", json.dumps(notebook, indent=1, ensure_ascii=False))
    _write(root, "requirements.txt", "pandas>=2.0\nnumpy>=1.24\nmatplotlib>=3.7\njupyter>=1.0\n")
    _write(root, "README.md", Template(
        "# $name\n\nProyecto de ciencia de datos generado por Tyrannus.\n\n"
        "## Cómo empezar\n\n```bash\n"
        "pip install -r requirements.txt\njupyter notebook analisis.ipynb\n```\n"
    ).substitute(name=name))
