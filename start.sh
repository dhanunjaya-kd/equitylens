#!/usr/bin/env bash
# EquityLens on Mac and Linux.
#
#   ./start.sh          first time: sets everything up (1-3 minutes); then starts EquityLens in the background
#                       and opens it in your browser. Already running? Just opens it.
#   ./start.sh stop     stops it
#   ./start.sh log      shows the live log (Ctrl+C to leave; EquityLens keeps running)
#   ./start.sh fg       runs it in this terminal instead (Ctrl+C stops it)
#
# Updates: EquityLens shows an "Update" icon when a new version is on GitHub; click it, then "Update & restart".
# (Or by hand: git pull, then ./start.sh - new Python packages are installed by themselves.)
set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"
BE="$ROOT/backend"
PORT="$(grep -m 1 -E '^[[:space:]]*EQL_PORT[[:space:]]*=' "$BE/.env" 2>/dev/null | cut -d= -f2 | tr -d ' "\r')"
PORT="${EQL_PORT:-${PORT:-8600}}"
URL="http://localhost:$PORT"
LOG="$BE/data/logs/equitylens.log"

running() { curl -fs -m 2 "$URL/api/health" >/dev/null 2>&1; }

open_app() {
  if [ "$(uname)" = "Darwin" ]; then open "$URL"                                           # Mac
  elif command -v xdg-open >/dev/null 2>&1; then (xdg-open "$URL" >/dev/null 2>&1 &)       # Linux desktop
  fi
  echo "EquityLens is running: $URL"
}

stop_app() {
  if curl -fs -m 3 -X POST "$URL/api/shutdown" >/dev/null 2>&1; then
    echo "EquityLens stopped."
    return 0
  fi
  local pid
  pid="$(cat "$BE/data/equitylens.pid" 2>/dev/null || true)"
  if [ -n "$pid" ] && kill "$pid" 2>/dev/null; then
    echo "EquityLens stopped."
  else
    echo "EquityLens was not running."
  fi
}

case "${1:-start}" in
  stop) stop_app; exit 0 ;;
  log)  mkdir -p "$(dirname "$LOG")"; touch "$LOG"; exec tail -n 50 -F "$LOG" ;;
  start)
    if ! command -v curl >/dev/null 2>&1; then
      echo "Install curl to start EquityLens in the background, or run ./start.sh fg in this terminal." >&2
      exit 1
    fi
    ;;
  setup|fg) ;;
  *) echo "Use: ./start.sh [stop|log|fg]"; exit 1 ;;
esac

if [ "${1:-start}" = "start" ] && running; then
  open_app
  exit 0
fi

# --- Python 3.11 or newer --------------------------------------------------------------------------
PY=""
for c in python3.13 python3.12 python3.11 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ]; then
  echo "EquityLens needs Python 3.11 or newer."
  echo "  Mac:   brew install python@3.12      (or download it from https://www.python.org/downloads/)"
  echo "  Linux: sudo apt install python3 python3-venv      (Fedora: sudo dnf install python3)"
  exit 1
fi

# --- one-time setup, and new packages after an update ----------------------------------------------
cd "$BE" || exit 1
if [ ! -x venv/bin/python ]; then
  echo "Setting up EquityLens (first time only, 1-3 minutes)..."
  "$PY" -m venv venv || { echo "Could not create the Python environment. Linux: sudo apt install python3-venv"; exit 1; }
fi
if ! cmp -s requirements.txt venv/eql_req.txt; then
  echo "Installing Python packages..."
  venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt || { echo "Package install failed (see above)."; exit 1; }
  cp requirements.txt venv/eql_req.txt
fi
mkdir -p data/logs
[ "${1:-start}" = "setup" ] && { echo "Set up. Start it with ./start.sh"; exit 0; }
[ "${1:-start}" = "fg" ] && exec venv/bin/python run.py

# --- start in the background and open it -----------------------------------------------------------
nohup venv/bin/python run.py >> data/logs/console.log 2>&1 &
server_pid=$!
echo "Starting EquityLens..."
for _ in $(seq 1 90); do
  if running; then open_app; echo "Stop it with ./start.sh stop  ·  live log: ./start.sh log"; exit 0; fi
  if ! kill -0 "$server_pid" 2>/dev/null; then
    echo "EquityLens exited before it was ready. Last lines of the log:"
    tail -n 20 data/logs/console.log
    exit 1
  fi
  sleep 1
done
echo "EquityLens did not start within 90 seconds. Last lines of the log:"
tail -n 20 data/logs/console.log
exit 1
