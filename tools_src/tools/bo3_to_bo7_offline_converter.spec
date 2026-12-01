# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the BO3 to BO7 Offline Converter (Windows).

Build on Windows ONLY - run build_bo3_to_bo7_offline_converter_exe.bat
(or .ps1) from the folder that holds bo3_to_bo7_offline_converter.pyw
(tools_src/tools/ in the dev repo). PyInstaller builds for the OS it
runs on, so this spec makes a Windows .exe only when run on Windows.
A Linux or Mac build from this spec is NOT a Windows .exe - do not
rename one.

One-file, windowed (no console), matching the other Blackwing tools
(tools_exe/README.txt). Keep the finished .exe in the same folder as
Blackwing Studio.exe - Studio launches a tool's own .exe from that
folder by the registry exe_name ("BO3 to BO7 Offline Converter").

Verified against the dev repo (main, 2026-12-01, read-only):
  registry entry tools_src/tools/registry/bo3_to_bo7_offline_converter.json:
    id "bo3_to_bo7_offline_converter",
    script "tools\\bo3_to_bo7_offline_converter.pyw",
    exe_name "BO3 to BO7 Offline Converter",
    helpers ["visual_bundle.py", "model_convert.py",
             "model_bundle_check.py"],
    needs "Python 3.12 with Map Maker dependencies; saved map project;
           source assets remain private".

READ THIS FIRST - this exe is NOT self-contained, unlike the other
Blackwing tools. bo3_to_bo7_offline_converter.pyw does NOT import its
helpers: it runs them as SUBPROCESSES through a real system Python
(run_tool() -> python_cmd() + [HERE/<helper>.py, ...], where
python_cmd() probes bw_paths.python312_candidates() for a Python 3.12
that can `import numpy, PIL`). So on the PC that RUNS the finished
.exe, a system Python 3.12 with numpy + Pillow must still be installed
and configured in the Blackwing paths - the frozen exe cannot run
those .py helpers by itself, and model_convert.py needs numpy at its
top level (`import numpy as np`) plus Pillow (lazy `from PIL import
Image`). The build scripts check for that Python before building, and
EXE_BUILD.md says the same for the run-time PC. If that Python is
missing at run time, the converter raises "Python 3.12 from Blackwing
paths is not configured" before converting anything.

Why the three helpers are datas (not hiddenimports):
  run_tool() addresses them as FILES - HERE/visual_bundle.py etc.,
  where HERE is the folder of the .pyw. In a one-file exe that folder
  is PyInstaller's temp dir (_MEIPASS), so the .py files must be
  bundled as datas landing in _MEIPASS root, or the subprocess calls
  fail with "file not found". They are modules in the source tree, but
  here they are executed as scripts, so datas is the right mechanism
  (hiddenimports would bundle them as importable modules, which
  run_tool() cannot execute). The build script refuses to build if any
  of the three is missing from the build folder - copy them in from
  tools_src/tools/ first; do not build without them.
  bw_paths IS imported as a module (top of the .pyw), so PyInstaller
  finds it by analysis; it is listed as a hiddenimport explicitly
  because the .pyw inserts its folder on sys.path by hand.

(12-01 main-PC merge: prepare_hina_input.py exists in tools/ and IS listed below; the old note follows.)
Known gap (old) - prepare_hina_input was NOT bundled and NOT listed:
  the .pyw lazily imports prepare_hina_input ONLY when the user picks
  a BO3 usermap folder (the ZoneTool fastfile inventory step). That
  file was NOT found anywhere in the dev repo on 2026-12-01: raw fetch
  of tools_src/tools/prepare_hina_input.py returned 404, and a full
  recursive tree listing (2,512 paths, main branch) contains zero
  matches for "prepare_hina". Do NOT add it as a hiddenimport until
  its real location is confirmed - the build would only warn and the
  exe would still fail at that step. Until then: the converter works
  for its main job (visual bundle -> model convert -> bundle check ->
  handoff ZIP) and the Hina-inventory step raises ImportError only
  when a usermap folder is selected. See EXE_BUILD.md.
"""

block_cipher = None

a = Analysis(
    ["bo3_to_bo7_offline_converter.pyw"],
    pathex=["."],
    binaries=[],
    datas=[
        # Run as SUBPROCESS SCRIPTS by run_tool() (HERE/<name>.py) - see
        # the docstring above. They must land in the frozen temp dir.
        ("visual_bundle.py", "."),
        ("model_convert.py", "."),
        ("model_bundle_check.py", "."),
    ],
    hiddenimports=[
        "bw_paths",
        # 12-01 merge: prepare_hina_input.py IS in the main-PC tools folder (stdlib only), so it is
        # bundled; the "known gap" note above was written against the older public repo copy.
        "prepare_hina_input",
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
    name="BO3 to BO7 Offline Converter",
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
