#!/bin/sh
# Opens DengueMonitor on this computer. Close with Ctrl+C.
cd "$(dirname "$0")" || exit 1
PY=$(command -v python3 || command -v python) || { echo "Falta Python 3: https://www.python.org/downloads/"; exit 1; }
URL="http://127.0.0.1:8000/"
echo "DengueMonitor en $URL (Ctrl+C para cerrar)"
(sleep 1; "$PY" -m webbrowser "$URL" >/dev/null 2>&1) &
exec "$PY" -m http.server 8000 --bind 127.0.0.1 --directory web/demo
