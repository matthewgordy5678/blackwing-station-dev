@echo off
REM ==========================================================================
REM  harvest_reexport.bat -- Harvest re-export helper (Blackwing Station)
REM
REM  Re-exports Matthew's real Harvest models with the new fixes
REM  (--pow2 nearest --mips + LOD0 dedup + winding report) and verifies
REM  each bundle with --deep. OFFLINE ONLY: nothing here loads models,
REM  textures or materials into BO7, and nothing touches Kronos, game
REM  memory, fastfiles or anti-tamper.
REM
REM  HOW TO USE
REM    1. Fill in the four settings below (or pass the same values as
REM       arguments -- arguments win over the settings below).
REM    2. Double-click this file, or run it from a command prompt.
REM    3. It runs `check` first (probe + bundle inventory), then `run`.
REM    4. Read harvest_reexport_report.md in the NEW output folder.
REM
REM  SAFETY
REM    * The converter writes to a NEW folder (--out). The original bundle
REM      and its original bw_models\ are left untouched until the new
REM      bundles verify. This script never deletes anything.
REM    * If --out already exists and is not empty, the run REFUSES.
REM    * NEVER put a real path in a shared copy of this file. The settings
REM      below are empty on purpose: fill them in on your own PC only.
REM
REM  RE-RUN NOTE: the LOD1-3 dedup and the winding FIX are sibling work
REM  that had not landed when this helper was built. The helper reports
REM  them as MISSING. Re-run this helper after they land in the tools dir.
REM ==========================================================================
setlocal

REM ======== EDIT THESE SETTINGS (on your PC only) ========
REM Visual bundle dir: the folder with manifest.json + rooms\ + textures\
REM   (the folder visual_bundle.py wrote for the Harvest project).
set HARVEST_BUNDLE=

REM NEW output folder for the re-exported bw_models (created by the run).
REM   Must NOT be the bundle itself and must NOT be bw_models\.
REM   Leave empty to auto-name it bw_models_reexport_YYYYMMDD_HHMMSS
REM   inside the bundle folder.
set HARVEST_OUT=

REM Tools dir: the folder with model_convert.py (dev repo tools_src\tools).
set BW_TOOLS_DIR=

REM Optional: only these rooms, comma-separated. Empty = all rooms.
set HARVEST_ROOMS=

REM Optional extra flags passed straight through (example: --skip-convert
REM to re-verify an existing output folder without converting again).
set EXTRA_ARGS=

REM ======== END OF SETTINGS -- nothing below needs editing ========
set SCRIPT_DIR=%~dp0
set PY=py -3.12

if not "%~1"=="" (
  REM Arguments given: pass them straight through to the Python helper.
  %PY% "%SCRIPT_DIR%harvest_reexport.py" %*
  goto :done
)

if "%HARVEST_BUNDLE%"=="" (
  echo ERROR: set HARVEST_BUNDLE at the top of this file, or pass arguments.
  echo   Example: harvest_reexport.bat run --bundle "C:\path\to\harvest_bundle" --tools "C:\path\to\blackwing-station-dev\tools_src\tools"
  exit /b 2
)
if "%BW_TOOLS_DIR%"=="" (
  echo ERROR: set BW_TOOLS_DIR at the top of this file, or pass arguments.
  exit /b 2
)

set RUN_ARGS=run --bundle "%HARVEST_BUNDLE%" --tools "%BW_TOOLS_DIR%"
if not "%HARVEST_OUT%"=="" set RUN_ARGS=%RUN_ARGS% --out "%HARVEST_OUT%"
if not "%HARVEST_ROOMS%"=="" set RUN_ARGS=%RUN_ARGS% --rooms "%HARVEST_ROOMS%"

echo [1/2] Probing tools and bundle...
%PY% "%SCRIPT_DIR%harvest_reexport.py" check --bundle "%HARVEST_BUNDLE%" --tools "%BW_TOOLS_DIR%"
if errorlevel 1 (
  echo CHECK FAILED -- fix the problem above and re-run.
  exit /b 1
)

echo.
echo [2/2] Re-exporting Harvest (new folder only -- originals untouched)...
%PY% "%SCRIPT_DIR%harvest_reexport.py" %RUN_ARGS% %EXTRA_ARGS%
set RC=%ERRORLEVEL%
echo.
if %RC%==0 (
  echo DONE -- verdict PASS. Read harvest_reexport_report.md in the new output folder.
  echo Next: open the re-exported models in the Model Viewer and confirm the fixed LODs still look right.
) else (
  echo DONE -- verdict FAIL (exit %RC%). Read harvest_reexport_report.md in the new output folder for the reason.
)
:done
endlocal
