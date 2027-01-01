@echo off
REM build_model_viewer_exe.bat - Windows .exe build for the Blackwing Model Viewer (adapted 12-01).
REM Double-click (or run from tools\). Makes tools\dist\"Blackwing Model Viewer.exe" with PyInstaller
REM (one-file, windowed). Needs Python 3.12 with numpy, Pillow and PyInstaller; it does NOT install anything.
REM See MODEL_VIEWER_EXE_BUILD.md.
setlocal
cd /d "%~dp0" || exit /b 1
echo Blackwing Model Viewer - Windows .exe build
py -3.12 --version || (echo FAILED: Python 3.12 ^(py -3.12^) was not found. & goto :fail)
py -3.12 -B build_all_exes.py --check --only model_viewer --out "%~dp0dist"
if "%ERRORLEVEL%"=="75" goto :held
if errorlevel 1 goto :fail
for %%f in (model_viewer.pyw model_viewer_core.py model_bundle_check.py model_convert.py model_viewer.spec) do (
  if not exist "%%f" (echo FAILED: %%f is missing - the exe needs it. & goto :fail)
)
py -3.12 -B -c "import numpy, PIL, PyInstaller" || (
  echo FAILED: numpy / Pillow / PyInstaller not installed for Python 3.12.
  echo Install them yourself: py -3.12 -m pip install numpy pillow pyinstaller
  goto :fail
)
echo Self-test before building (checked-in test bundle must PASS):
py -3.12 -B model_viewer_core.py check tests\test_bundle\bw_models --quiet || (echo FAILED: self-test did not pass. & goto :fail)
py -3.12 -B build_all_exes.py --only model_viewer --out "%~dp0dist"
if "%ERRORLEVEL%"=="75" goto :held
if errorlevel 1 goto :fail
if not exist "dist\Blackwing Model Viewer.exe" (echo FAILED: the .exe was not produced. & goto :fail)
echo Build OK: dist\Blackwing Model Viewer.exe
echo Copy it into the folder that holds Blackwing Studio.exe (Studio finds it by exe_name "Blackwing Model Viewer").
echo The .exe is not signed: SmartScreen may warn on first run - see MODEL_VIEWER_EXE_BUILD.md.
if /i not "%~1"=="nopause" pause
exit /b 0
:held
if /i not "%~1"=="nopause" pause
exit /b 75
:fail
echo BUILD FAILED. See MODEL_VIEWER_EXE_BUILD.md.
if /i not "%~1"=="nopause" pause
exit /b 1
