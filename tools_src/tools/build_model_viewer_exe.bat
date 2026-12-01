@echo off
REM build_model_viewer_exe.bat - Windows .exe build for the Blackwing Model Viewer (adapted 12-01).
REM Double-click (or run from tools\). Makes tools\dist\"Blackwing Model Viewer.exe" with PyInstaller
REM (one-file, windowed). Needs Python 3.12 with numpy, Pillow and PyInstaller; it does NOT install anything.
REM See MODEL_VIEWER_EXE_BUILD.md.
setlocal
cd /d "%~dp0"
echo Blackwing Model Viewer - Windows .exe build
py -3.12 --version || (echo FAILED: Python 3.12 ^(py -3.12^) was not found. & goto :fail)
for %%f in (model_viewer.pyw model_viewer_core.py model_bundle_check.py model_convert.py model_viewer.spec) do (
  if not exist "%%f" (echo FAILED: %%f is missing - the exe needs it. & goto :fail)
)
py -3.12 -c "import numpy, PIL, PyInstaller" || (
  echo FAILED: numpy / Pillow / PyInstaller not installed for Python 3.12.
  echo Install them yourself: py -3.12 -m pip install numpy pillow pyinstaller
  goto :fail
)
echo Self-test before building (checked-in test bundle must PASS):
py -3.12 model_viewer_core.py check tests\test_bundle\bw_models --quiet || (echo FAILED: self-test did not pass. & goto :fail)
py -3.12 -m PyInstaller --noconfirm --clean model_viewer.spec || (echo FAILED: PyInstaller reported an error. & goto :fail)
if not exist "dist\Blackwing Model Viewer.exe" (echo FAILED: the .exe was not produced. & goto :fail)
echo Build OK: dist\Blackwing Model Viewer.exe
echo Copy it into the folder that holds Blackwing Studio.exe (Studio finds it by exe_name "Blackwing Model Viewer").
echo The .exe is not signed: SmartScreen may warn on first run - see MODEL_VIEWER_EXE_BUILD.md.
pause
exit /b 0
:fail
echo BUILD FAILED. See MODEL_VIEWER_EXE_BUILD.md.
pause
exit /b 1
