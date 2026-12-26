@echo off
REM run_overnight_one_map.bat - OVERNIGHT ALL-MAPS TEST, ONE MAP AT A TIME.
REM Copy this file + tester_one_map.py into tools_src\tools\ first (see INTEGRATION.md).
REM
REM This script itself NEVER launches BO7. It only runs the checks and then
REM the established tester (bo7_test_runner.py --overnight), which is the
REM tool that launches BO7 and clicks through the menus -- run it when
REM Matthew / main-pc Claude are ready for the in-game part, one map at a time.
REM
REM   1. check: whole-bundle vs one-map slot counts (read-only, exit 1 if any
REM      one-map install would not fit the 64-script cap).
REM   2. dry run: the overnight loop, printing every step, changing nothing.
REM      Read it: every map must say "project" (one-map plan) and
REM      "script cap: N of 64" under the cap. If any map is SKIPped, fix that
REM      first (usually: build the pack, or park a mod).
REM   3. the real overnight run. It parks the whole bundle first, then walks
REM      all 11 maps one at a time, and writes the morning report to
REM      data\autotest\reports\overnight_<date>.md/.json
REM
REM Usage:  run_overnight_one_map.bat [--maps k1,k2] [--minutes 8] [--hours 9]
REM   --maps limits the run to those pack keys (e.g. one map to smoke-test).
REM Pass-through args go to the overnight command (step 3) only.
setlocal
cd /d %~dp0
py -3.12 tools\tester_one_map.py check --bundle maps
if errorlevel 1 (
  echo CHECK FAILED: a one-map install would not fit the 64-script cap. Fix it before tonight.
  exit /b 1
)
py -3.12 tools\bo7_test_runner.py --overnight --bundle maps --plan maps --dry-run %*
if errorlevel 1 (
  echo DRY RUN FAILED: read the steps above; a map would not run.
  exit /b 1
)
echo.
echo DRY RUN OK. Starting the real overnight run -- do not use the PC meanwhile.
echo STOP: hold Esc for 2 s in the Auto Tester window, or use its STOP button.
py -3.12 tools\bo7_test_runner.py --overnight --bundle maps --plan maps %*
if errorlevel 1 (
  echo OVERNIGHT RUN ENDED WITH A PROBLEM -- see data\autotest\reports\overnight_<date>.md
  exit /b 1
)
echo OVERNIGHT DONE -- see data\autotest\reports\overnight_<date>.md
