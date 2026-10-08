#!/usr/bin/env bash
# Launcher for the Apple Automation API Server (macOS / Linux).
# Usage: chmod +x run.sh && ./run.sh

set -u
cd "$(dirname "$0")" || exit 1

echo "==================================================="
echo "      Launching Apple Automation API Server"
echo "==================================================="
echo

# 1. Find a Python 3 interpreter
if command -v python3 >/dev/null 2>&1; then
    SYS_PY="python3"
elif command -v python >/dev/null 2>&1 && python -c 'import sys; sys.exit(0 if sys.version_info[0] == 3 else 1)' 2>/dev/null; then
    SYS_PY="python"
else
    echo "[ERROR] Python 3 is not installed or not on PATH."
    echo "Install Python 3.10 or newer and try again."
    exit 1
fi

# 2. Find the virtual environment. Prefer an existing "venv", then ".venv".
VENV_DIR=""
if [ -x "venv/bin/python" ]; then
    VENV_DIR="venv"
elif [ -x ".venv/bin/python" ]; then
    VENV_DIR=".venv"
fi

if [ -z "$VENV_DIR" ]; then
    echo "[INFO] No virtual environment found. Creating \"venv\"..."
    if ! "$SYS_PY" -m venv venv; then
        echo "[ERROR] Failed to create the virtual environment."
        echo "On Debian/Ubuntu you may need: sudo apt install python3-venv"
        exit 1
    fi
    VENV_DIR="venv"
    echo "[OK] Virtual environment created."
else
    echo "[INFO] Using virtual environment: $VENV_DIR"
fi

PY="$PWD/$VENV_DIR/bin/python"
STAMP="$VENV_DIR/requirements.installed"

# 3. Install dependencies only when requirements.txt changed since last install
if [ -f "requirements.txt" ]; then
    if [ -f "$STAMP" ] && cmp -s "requirements.txt" "$STAMP"; then
        echo "[INFO] Dependencies are up to date."
    else
        echo "[INFO] Installing dependencies from requirements.txt..."
        "$PY" -m pip install --upgrade pip --quiet
        if ! "$PY" -m pip install -r requirements.txt; then
            echo "[ERROR] Failed to install dependencies."
            exit 1
        fi
        cp "requirements.txt" "$STAMP"
    fi
else
    echo "[WARNING] requirements.txt not found. Skipping package installation."
fi

# Always make sure the Playwright Chromium browser is installed (quick no-op if present)
echo "[INFO] Checking Playwright Chromium browser..."
if ! "$PY" -m playwright install chromium; then
    echo "[WARNING] Could not install Chromium. Check your internet connection and that playwright is installed."
fi

echo
echo "==================================================="
echo "  Starting API server - dashboard at http://127.0.0.1:8000"
echo "  Press Ctrl+C to stop it."
echo "==================================================="
echo

# 4. Open the dashboard in the browser after a short delay (best effort)
URL="http://127.0.0.1:8000"
(
    sleep 3
    if command -v open >/dev/null 2>&1; then
        open "$URL" >/dev/null 2>&1
    elif command -v xdg-open >/dev/null 2>&1; then
        xdg-open "$URL" >/dev/null 2>&1
    fi
) &

# 5. Run the API server
"$PY" api_server.py
CODE=$?

echo
if [ "$CODE" -ne 0 ] && [ "$CODE" -ne 130 ]; then
    echo "[ERROR] Application exited with error code $CODE."
else
    echo "[INFO] Server stopped."
fi

exit "$CODE"