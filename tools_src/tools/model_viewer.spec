# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Blackwing Model Viewer (Windows). Adapted 12-01 from the second Model Viewer upload.

Build on Windows only: run build_model_viewer_exe.bat (or .ps1) in tools\ (this folder). See MODEL_VIEWER_EXE_BUILD.md.
One-file, windowed (no console), exe name = registry exe_name "Blackwing Model Viewer".

Our viewer is model_viewer.pyw (Tk GUI) + model_viewer_core.py (loader / checks / renderer). The core imports
model_bundle_check (bw_model checks, at check time) and model_convert (source OBJ reader, lazily), so all three are
hidden imports. numpy + Pillow are REQUIRED (textures, renderer) - do not exclude them.
`check` mode works in the exe too (exit code 0 PASS / 1 FAIL / 2 no model), but a windowed exe prints nothing;
use `py -3.12 model_viewer_core.py check <path>` from source to read the report.
"""

block_cipher = None

a = Analysis(
    ["model_viewer.pyw"],
    pathex=["."],
    binaries=[],
    datas=[],
    hiddenimports=["model_viewer_core", "model_bundle_check", "model_convert",
                   "PIL.Image", "PIL.ImageDraw", "PIL.ImageTk", "numpy"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["lupa", "matplotlib", "scipy", "pandas"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="Blackwing Model Viewer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,          # UPX can trip antivirus heuristics
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)
