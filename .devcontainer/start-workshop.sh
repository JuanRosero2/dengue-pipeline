#!/usr/bin/env bash
set -euo pipefail

PORT="${MARIMO_PORT:-2718}"
HOST="0.0.0.0"

is_listening() {
  .venv/bin/python -c \
    "import socket, sys; s = socket.socket(); rc = 0 if s.connect_ex(('127.0.0.1', int(sys.argv[1]))) == 0 else 1; s.close(); sys.exit(rc)" \
    "$PORT"
}

if [[ ! -x .venv/bin/marimo ]]; then
  export PATH="$HOME/.local/bin:$PATH"
  uv sync --locked
fi

# Do not start a second server if port 2718 is already listening.
if is_listening; then
  exit 0
fi

ARGS=(
  edit
  notebooks/workshop.py
  --host "$HOST"
  --port "$PORT"
  --headless
  --no-token
  --no-sandbox
  --skip-update-check
)

if [[ -n "${CODESPACE_NAME:-}" && -n "${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-}" ]]; then
  ARGS+=(--allow-origins "https://${CODESPACE_NAME}-${PORT}.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN}")
fi

nohup .venv/bin/marimo "${ARGS[@]}" </dev/null >/tmp/marimo.log 2>&1 &

# Wait briefly so Codespaces does not open the port before marimo accepts connections.
for _ in $(seq 1 20); do
  if is_listening; then
    exit 0
  fi
  sleep 0.5
done
