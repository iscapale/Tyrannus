# -*- mode: python ; coding: utf-8 -*-
"""
Spec de PyInstaller para empaquetar Tyrannus como carpeta portable
("--onedir"), pensada para copiarse a un USB y correr en cualquier PC
Linux sin tener que instalar Python ni ninguna dependencia ahí.

Por qué --onedir y no --onefile: --onefile empaqueta todo en un solo
binario que, en CADA arranque, se descomprime entero a una carpeta
temporal (más lento, y puede fallar si /tmp está montado "noexec", algo
común en USBs o en PCs ajenas endurecidas). --onedir en cambio genera
una carpeta ya lista (dist/Tyrannus/) que se copia tal cual al USB y se
ejecuta directo — justo lo que hace falta acá.

Uso (ver build_portable.sh, que hace esto mismo con un solo comando):
    pyinstaller --noconfirm Tyrannus.spec
"""
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None
# PyInstaller ejecuta este .spec con exec(), SIN que "__file__" exista en
# su espacio de nombres — la forma correcta de ubicar la carpeta del
# proyecto acá es con SPECPATH, una variable que el propio PyInstaller
# inyecta (ver documentación oficial de archivos .spec).
project_root = os.path.abspath(SPECPATH)

# jedi y pygments traen sus propios archivos de datos (stubs de
# autocompletado, definiciones de lexers) que PyInstaller no detecta
# solo por analizar los imports — hay que pedírselos explícitamente o
# el ejecutable final arranca pero el autocompletado/resaltado fallan
# en silencio (justo el tipo de bug que no se nota hasta usarlo ya en
# la PC de destino, lejos de donde se compiló).
datas = []
datas += collect_data_files("jedi")
datas += collect_data_files("parso")  # jedi depende de parso para el AST
datas += collect_data_files("pygments")
datas += [(os.path.join(project_root, "codeditor", "assets"), "codeditor/assets")]

hiddenimports = []
hiddenimports += collect_submodules("pygments.lexers")
hiddenimports += collect_submodules("pygments.styles")
hiddenimports += ["pyflakes.api", "pyflakes.reporter"]

a = Analysis(
    ["main.py"],
    pathex=[project_root],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    cipher=block_cipher,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Tyrannus",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Tyrannus",
)

# En macOS, además de la carpeta dist/Tyrannus/ (con el binario Unix
# suelto adentro), armamos un Tyrannus.app de verdad -- lo que la gente
# espera poder abrir con doble clic en un Mac. No se puede probar esto en
# la nube (no hay Mac acá): si algo no termina de andar bien, ajustarlo
# una vez que corra en una Mac real.
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Tyrannus.app",
        icon=None,
        bundle_identifier="com.tyrannus.editor",
        info_plist={
            "CFBundleName": "Tyrannus",
            "CFBundleDisplayName": "Tyrannus",
            "CFBundleShortVersionString": "1.0.0",
            "NSHighResolutionCapable": True,
        },
    )
