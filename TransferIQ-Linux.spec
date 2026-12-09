# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve()
datas = [
    (str(ROOT / "index.html"), "."),
    (str(ROOT / "styles.css"), "."),
    (str(ROOT / "app.js"), "."),
    (str(ROOT / "manifest.webmanifest"), "."),
    (str(ROOT / "sw.js"), "."),
    (str(ROOT / "VERSION"), "."),
]
datas += [
    (str(migration), "database/migrations")
    for migration in (ROOT / "database" / "migrations").glob("*.sql")
]
binaries = []
hiddenimports = []
for package in (
    "fastapi", "starlette", "uvicorn", "anyio", "paramiko",
    "keyring", "argon2", "bcrypt", "cryptography",
):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden
hiddenimports += collect_submodules("uvicorn")
hiddenimports += collect_submodules("keyring.backends")
hiddenimports += collect_submodules("tkinter")

engine_analysis = Analysis(
    ["engine/run_engine.py"],
    pathex=[str(ROOT / "engine")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "pyftpdlib"],
    noarchive=False,
)
engine_pyz = PYZ(engine_analysis.pure)
engine_exe = EXE(
    engine_pyz,
    engine_analysis.scripts,
    engine_analysis.binaries,
    engine_analysis.datas,
    [],
    name="transferiq-engine",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)

picker_analysis = Analysis(
    ["engine/transferiq/picker_helper.py"],
    pathex=[str(ROOT / "engine")],
    binaries=[],
    datas=[],
    hiddenimports=collect_submodules("tkinter"),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
picker_pyz = PYZ(picker_analysis.pure)
picker_exe = EXE(
    picker_pyz,
    picker_analysis.scripts,
    picker_analysis.binaries,
    picker_analysis.datas,
    [],
    name="transferiq-picker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)
