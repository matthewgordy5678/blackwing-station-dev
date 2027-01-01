@echo off
setlocal
cd /d "%~dp0" || exit /b 1
py -3.12 -B tools\bw_exe_build.py station
set "RC=%ERRORLEVEL%"
if "%RC%"=="75" goto :done
if not "%RC%"=="0" echo BUILD FAILED - see the diagnostic above.
:done
if /i not "%~1"=="nopause" pause
exit /b %RC%
