# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Blackwing Map Pick (Windows).

Build on Windows ONLY - run build_map_pick_exe.bat (or .ps1) from the
folder that holds map_pick.pyw (tools_src/tools/ in the dev repo).
PyInstaller builds for the OS it runs on, so this spec makes a Windows
.exe only when run on Windows. A Linux or Mac build from this spec is
NOT a Windows .exe - do not rename one.

One-file, windowed (no console), matching the other Blackwing tools
(tools_exe/README.txt): each .exe carries its own Python 3.12 + tkinter
and needs no Python install. Keep the finished .exe in the same folder
as Blackwing Studio.exe - Studio launches a tool's own .exe from that
folder by the registry exe_name ("Blackwing Map Pick").

Verified against the dev repo (main, 2026-12-01, read-only):
  registry entry tools_src/tools/registry/map_pick.json:
    id "map_pick", script "tools\\map_pick.pyw",
    exe_name "Blackwing Map Pick",
    helpers ["tools\\map_pick.py"],
    needs "Python 3.12 (stdlib + Tk)".

Entry point: map_pick.pyw is a two-line shim - it inserts its own
folder on sys.path, imports map_pick, and calls
map_pick.open_window(None). map_pick.py statically imports map_import
(the store writer: bundle_stores, KRONOS, STAGING, HOST_TITLES), and
map_import statically imports bo3_room_to_bo7_geo, map_maker_core and
import_sources. The whole chain is stdlib + local modules + tkinter;
no third-party package is needed. The hiddenimports below list that
chain explicitly so the frozen exe keeps it even where an import is
function-level in some other caller (map_import is also imported
lazily by wall_piece_check / bo7_test_runner).

No data files are needed: the picker reads the installed bundle
stores (kronos/mods) and the workbench at run time, same as source.
"""

block_cipher = None

a = Analysis(
    ["map_pick.pyw"],
    pathex=["."],
    binaries=[],
    datas=[],
    hiddenimports=[
        "map_pick",
        "map_import",
        "bo3_room_to_bo7_geo",
        "map_maker_core",
        "import_sources",
        "bw_paths",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "lupa",
        "matplotlib",
        "scipy",
        "pandas",
    ],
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
    name="Blackwing Map Pick",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # UPX can trip antivirus heuristics; the other tools ship without it.
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # windowed: no console window.
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,  # no .ico shipped for this tool yet; Studio shows its own icon.
)
