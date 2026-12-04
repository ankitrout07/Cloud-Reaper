# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Cloud-Reaper Windows build.

Produces a onedir bundle in ``dist/CloudReaper/`` containing:
  - CloudReaper.exe            (launcher: Go unified engine + uvicorn)
  - _internal/                 (Python runtime, bundled modules, data files)
  - bin/reaper-engine.exe      (copied in by installer/build.ps1, not here)

The Python code resolves its "repo root" by walking up from __file__ looking
for pyproject.toml, so the installer ships a pyproject.toml at {app} root and
drops the Go binary at {app}/bin/ — both runtimes then share {app}/data/reaper.db.
"""

from PyInstaller.utils.hooks import collect_submodules

block_cipher = None

# ---------------------------------------------------------------------------
# Hidden imports: everything under the ``reaper`` package is bundled so lazy
# (function-level) imports such as routers, collectors and engine modules are
# never missed by static analysis.
# ---------------------------------------------------------------------------
hiddenimports = collect_submodules("reaper")
hiddenimports += [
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
    "google.genai",
    "openai",
    "anthropic",
]

# ---------------------------------------------------------------------------
# Optional heavyweight dependencies whose imports are guarded by try/except in
# the codebase.  Excluding them keeps the installer small; the features degrade
# gracefully (local semantic search, FAISS, PDF export, GPU boosting).
# ---------------------------------------------------------------------------
excludes = [
    "torch",
    "torchvision",
    "torchaudio",
    "tensorflow",
    "sentence_transformers",
    "transformers",
    "faiss",
    "faiss_cpu",
    "xgboost",
    "lightgbm",
    "weasyprint",
    "pytest",
    "ruff",
    "mypy",
    "IPython",
    "jupyter",
    "notebook",
]

datas = [
    ("../src/reaper/web/templates", "reaper/web/templates"),
    ("../src/reaper/web/static", "reaper/web/static"),
    ("../src/reaper/engine/price_book.yaml", "reaper/engine"),
]

a = Analysis(
    ["reaper_launcher.py"],
    pathex=["../src"],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CloudReaper",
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
    icon="../src/reaper/web/static/assets/favicon.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CloudReaper",
)
