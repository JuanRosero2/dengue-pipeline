@echo off
rem Opens DengueMonitor on this computer. Close this window to stop it.
cd /d "%~dp0"
set "PY="
py -3 -c "pass" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "pass" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo Falta Python 3: https://www.python.org/downloads/
  pause
  exit /b 1
)
echo DengueMonitor en http://127.0.0.1:8000/  - cierre esta ventana para detenerlo
start "" http://127.0.0.1:8000/
%PY% -m http.server 8000 --bind 127.0.0.1 --directory web\demo
pause
