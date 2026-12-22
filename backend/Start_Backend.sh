#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

echo "=========================================================="
echo " STARTING AI WILDLIFE MONITORING & DRONE BMS BACKEND"
echo "=========================================================="

# 1. Activate project virtual environment (.venv) if present
if [[ -f "$PROJECT_DIR/.venv/bin/activate" ]]; then
    # shellcheck disable=SC1091
    source "$PROJECT_DIR/.venv/bin/activate"
    echo "[ENV] Activated virtual environment: $PROJECT_DIR/.venv"
else
    echo "[ENV] Warning: .venv not found, using system Python: $(command -v python3)"
fi

# 2. Load .env variables safely if present
if [[ -f "$PROJECT_DIR/.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "$PROJECT_DIR/.env"
    set +a
    echo "[ENV] Loaded variables from $PROJECT_DIR/.env"
fi

# Writable matplotlib cache prevents config dir warnings
export MPLCONFIGDIR="${MPLCONFIGDIR:-/tmp/matplotlib}"
mkdir -p "$MPLCONFIGDIR" "$PROJECT_DIR/outputs" "$PROJECT_DIR/logs"

# 3. Verify essential Python dependencies before launch
if ! python3 -c "import fastapi, uvicorn, sqlalchemy, cv2, torch, ultralytics, supervision" >/dev/null 2>&1; then
    echo "[ERROR] Missing core Python dependencies in $(command -v python3)." >&2
    echo "        Activate/create .venv and install dependencies from requirements.txt." >&2
    exit 1
fi

HOST="${API__HOST:-0.0.0.0}"
PORT="${API__PORT:-8000}"

# 4. Prevent duplicate uvicorn backend instances on the same app/port
if pgrep -f "[u]vicorn (main|api\.main):app" >/dev/null 2>&1; then
    echo "[PROC] Stopping previous uvicorn backend instance..."
    pkill -TERM -f "[u]vicorn (main|api\.main):app" || true
    for _ in 1 2 3 4 5; do
        pgrep -f "[u]vicorn (main|api\.main):app" >/dev/null 2>&1 || break
        sleep 0.5
    done
    if pgrep -f "[u]vicorn (main|api\.main):app" >/dev/null 2>&1; then
        pkill -KILL -f "[u]vicorn (main|api\.main):app" || true
        sleep 0.5
    fi
fi

trap 'echo ""; echo "[SHUTDOWN] Stopping backend cleanly..."; exit 0' SIGINT SIGTERM

echo "[API] URL:      http://${HOST}:${PORT}"
echo "[API] Docs:     http://localhost:${PORT}/docs"
echo "[API] Live Cam: http://localhost:${PORT}/live?camera_id=usb_0"

exec python3 -m uvicorn main:app --host "$HOST" --port "$PORT"
