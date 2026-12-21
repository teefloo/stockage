# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Stockage (macOS .app + Windows onedir executable).

Build on each target OS:
  pyinstaller --noconfirm --clean packaging/Stockage.spec
Set STOCKAGE_ARCH=universal2 (default on macOS) or arm64 / x86_64.
"""
import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
SERVER = os.path.join(ROOT, "server")
DIST = os.path.join(ROOT, "dist")
ASSETS = os.path.join(ROOT, "packaging", "assets")
ARCH = os.environ.get("STOCKAGE_ARCH", "universal2" if sys.platform == "darwin" else None)
VERSION = os.environ.get("STOCKAGE_VERSION", "1.1.0")

datas = [(DIST, "dist"), (os.path.join(ROOT, "package.json"), ".")]
hiddenimports = [
    "server", "common", "platforms", "db", "rules", "scanner", "apps", "enrich",
    "duplicates", "ops", "dashboard", "access", "update",
]
if sys.platform == "darwin":
    hiddenimports += ["plistlib"]
elif sys.platform == "win32":
    hiddenimports += ["winreg", "csv"]

a = Analysis(
    [os.path.join(ROOT, "launcher.py")],
    pathex=[SERVER, ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "pydoc", "doctest", "test"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe_kwargs = dict(
    name="Stockage",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)
if sys.platform == "darwin":
    exe_kwargs["target_arch"] = ARCH
    icon_file = os.path.join(ASSETS, "Stockage.icns")
    if os.path.exists(icon_file):
        exe_kwargs["icon"] = icon_file
elif sys.platform == "win32":
    icon_file = os.path.join(ASSETS, "Stockage.ico")
    if os.path.exists(icon_file):
        exe_kwargs["icon"] = icon_file

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    **exe_kwargs,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Stockage",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Stockage.app",
        icon=os.path.join(ASSETS, "Stockage.icns") if os.path.exists(os.path.join(ASSETS, "Stockage.icns")) else None,
        bundle_identifier="com.stockage.audit",
        info_plist={
            "CFBundleDisplayName": "Stockage",
            "CFBundleName": "Stockage",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
            "LSUIElement": False,
            "NSRequiresAquaSystemAppearance": False,
            "NSHumanReadableCopyright": "Audit et nettoyage local du stockage. Aucune donnée envoyée.",
        },
    )
