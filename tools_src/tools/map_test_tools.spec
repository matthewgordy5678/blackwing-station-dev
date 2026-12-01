# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Blackwing Map Test Tools (Windows).

Build on Windows ONLY - run build_map_test_tools_exe.bat (or .ps1) from
the folder that holds map_test_tools.pyw (tools_src/tools/ in the dev
repo). PyInstaller builds for the OS it runs on, so this spec makes a
Windows .exe only when run on Windows. A Linux or Mac build from this
spec is NOT a Windows .exe - do not rename one.

One-file, windowed (no console), matching the other Blackwing tools
(tools_exe/README.txt): each .exe carries its own Python 3.12 + tkinter
and needs no Python install. Keep the finished .exe in the same folder
as Blackwing Studio.exe - Studio launches a tool's own .exe from that
folder by the registry exe_name ("Blackwing Map Test Tools").

Verified against the dev repo (main, 2026-12-01, read-only):
  registry entry tools_src/tools/registry/map_test_tools.json:
    id "map_test_tools", script "tools\\map_test_tools.pyw",
    exe_name "Blackwing Map Test Tools",
    helpers ["tools\\bo7_test_runner.py", "tools\\wall_piece_check.py",
      "tools\\nav_survey.py", "tools\\sound_budget.py", "tools\\map_pick.py",
      "tools\\test_runner\\prep_desktop.ps1", "tools\\auto_tester_core.py",
      "data\\autotest\\pack_match.json", "data\\autotest\\safety.json"],
    needs "Python 3.12 (stdlib + Tk); BO7 + Kronos only for a real test run".

Why each hiddenimport is listed (PyInstaller only sees static imports;
map_test_tools.pyw calls its helpers through function-level imports,
so they would be missed otherwise):
  bo7_test_runner, wall_piece_check, nav_survey, sound_budget, map_pick
    - the five tools the window's buttons call (all imported lazily
      inside map_test_tools.pyw methods).
  auto_tester_core - imported statically by bo7_test_runner, but listed
    explicitly: it is the one copy of clicks / screenshots / process +
    prompt checks, and the test run is useless without it.
  bw_paths - shared folder settings, imported by bo7_test_runner,
    wall_piece_check, nav_survey and bo3_room_to_bo7_geo.
  bo3_room_to_bo7_geo, map_maker_core - imported statically by
    wall_piece_check / nav_survey (and by map_import).
  map_import, import_sources - imported lazily by wall_piece_check,
    bo7_test_runner and map_pick (pack helpers, store writer); map_import
    itself statically imports bo3_room_to_bo7_geo, map_maker_core and
    import_sources. All stdlib + local modules: no third-party package
    is needed anywhere in this chain.

Why prep_desktop.ps1 is a data file:
  bo7_test_runner._ps() runs powershell on HELPERS/prep_desktop.ps1,
  where HELPERS = <tools dir>/test_runner, and its self-check reports
  "fail" when that file is absent. In a one-file exe the tools dir is
  the PyInstaller temp dir, so the .ps1 must be bundled as data into
  test_runner/ or the real test run cannot prep the desktop.
  The data\\autotest\\*.json click scripts are NOT bundled: they are
  workbench data, read at run time from <workbench>/data/autotest/
  (auto_tester_core.SCRIPTS_DIR). The exe's self-check reports them
  missing if the workbench is not set up - same as running from source.

What is NOT bundled, on purpose:
  numpy / Pillow - nothing in this chain imports them statically, and
  bo3_room_to_bo7_geo.py's own comment says numpy "is not bundled".
  The two features that want them degrade gracefully in the exe:
  geo.render_fit / render_survey skip the PNG ("no Pillow in this
  Python") and auto_tester_core's draw-points step prints "(Pillow
  missing...)". One exception: geo.fit_footprint() (nav-survey
  footprint fit via survey_analyze) imports numpy at call time with no
  fallback, so that one survey path raises ImportError in the exe;
  nav_survey.fit() itself is pure Python and works.
  lupa / matplotlib / scipy / pandas are excluded, as in the Model
  Viewer spec - no tool in this chain uses them.
"""

block_cipher = None

a = Analysis(
    ["map_test_tools.pyw"],
    pathex=["."],
    binaries=[],
    datas=[
        # powershell helper run by bo7_test_runner._ps() from <tools>/test_runner/
        ("test_runner/prep_desktop.ps1", "test_runner"),
    ],
    hiddenimports=[
        "bo7_test_runner",
        "wall_piece_check",
        "nav_survey",
        "sound_budget",
        "map_pick",
        "auto_tester_core",
        "bw_paths",
        "bo3_room_to_bo7_geo",
        "map_maker_core",
        "map_import",
        "import_sources",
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
    name="Blackwing Map Test Tools",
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
