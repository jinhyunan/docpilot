# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

# PyInstaller exec's the spec without injecting __file__, so rely on
# SPECPATH (global provided by PyInstaller, points at the spec's directory).
project_root = Path(SPECPATH).resolve()
backend_root = project_root
static_dir = backend_root / "static"

datas = []
if static_dir.exists():
    datas.append((str(static_dir), "static"))
# Intentionally NOT bundling backend/data/. It is runtime state
# (docpilot.db, encrypted secrets, user uploads). The running executable
# resolves it next to sys.executable via config.build_paths() and
# creates it on first launch. Baking it into the PyInstaller bundle
# would embed stale paths / stale secrets from the build machine.

hiddenimports = [
    "fastapi",
    "starlette",
    "pydantic",
    "pydantic_core",
    "httpx",
    "httpcore",
    "anyio",
    "python_multipart",
    "uvicorn",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "pandas",
    "openpyxl",
    "reportlab",
    "aiosqlite",
    "cryptography",
]


a = Analysis(
    ["main.py"],
    pathex=[str(backend_root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DocPilot",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="DocPilot",
)
