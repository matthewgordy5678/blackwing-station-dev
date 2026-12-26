@echo off
setlocal
cd /d "%~dp0" || exit /b 1
py -3.12 -B tools\build_station.py
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo BUILD FAILED - see the diagnostic above.
if /i not "%~1"=="nopause" pause
exit /b %RC%
