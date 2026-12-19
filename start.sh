#!/usr/bin/env sh
# One-click start for macOS/Linux: installs what's missing, builds the app,
# starts the backtest server and opens http://localhost:8000
set -e
cd "$(dirname "$0")"
PY=$(command -v python3 || command -v python)
"$PY" -m pip install --quiet -r requirements.txt
cd frontend
[ -d node_modules ] || npm install
npm run build
cd ..
exec "$PY" -m backtest.server --open
