# Blackwing Model Viewer - Windows .exe build

Adapted 12-01 from the second Model Viewer (owner upload) for our viewer:
`model_viewer.pyw` (GUI) + `model_viewer_core.py` (loader / checks / renderer) + `model_bundle_check.py`
(bw_model checks) + `model_convert.py` (source OBJ reader). Not built yet - nobody has run PyInstaller on it.

- Name: `Blackwing Model Viewer.exe` (Blackwing Studio finds it by the registry `exe_name`).
- PyInstaller one-file, windowed (no console). Carries its own Python 3.12, Tk, numpy and Pillow.
- Offline only, like the source tool: reads model folders / bundles on this PC, never touches BO7 or Kronos,
  never installs or publishes anything.

## Build (Windows only)

Needs Python 3.12 with numpy, Pillow and PyInstaller. The build scripts do NOT install anything; if something is
missing they stop and print the command, which you run yourself:

```
py -3.12 -m pip install numpy pillow pyinstaller
```

Then from `tools\`:

- double-click `build_model_viewer_exe.bat`, or
- `powershell -ExecutionPolicy Bypass -File build_model_viewer_exe.ps1`, or by hand:
  `py -3.12 -m PyInstaller --noconfirm --clean model_viewer.spec`

The scripts first run `model_viewer_core.py check tests\test_bundle\bw_models` (must PASS), then build into
`tools\dist\Blackwing Model Viewer.exe` (work files in `tools\build\`). Copy the .exe into the folder that holds
`Blackwing Studio.exe`.

## Notes

- `model_viewer.spec` lists `model_viewer_core`, `model_bundle_check` and `model_convert` as hidden imports, so the
  exe needs no loose .py files next to it. Do not exclude numpy or Pillow (the renderer and textures need them).
- `check` mode works in the exe (exit code 0 PASS / 1 FAIL / 2 no model found), but a windowed exe prints nothing.
  To read the report, run from source: `py -3.12 tools\model_viewer_core.py check <path>`.
- Screenshots from the exe go to `data\model_viewer_shots\` next to the exe (from source: the workbench `data\`).
- The .exe is not signed. SmartScreen / antivirus may flag PyInstaller one-file programs; "More info > Run anyway"
  only for a copy you built yourself. The source version (`py -3.12 tools\model_viewer.pyw`) always works.
