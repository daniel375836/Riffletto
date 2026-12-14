#!/bin/sh
set -eu
RIFFLETTO_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
RIFFLETTO_STATE="${XDG_STATE_HOME:-$HOME/.local/state}/riffletto"
mkdir -p "$RIFFLETTO_STATE"
cd "$RIFFLETTO_ROOT"
export GTK_USE_PORTAL="${GTK_USE_PORTAL:-1}"
if [ -x .venv/bin/python ]; then
 exec .venv/bin/python desktop.py >> "$RIFFLETTO_STATE/app.log" 2>&1
else
 exec python3 desktop.py >> "$RIFFLETTO_STATE/app.log" 2>&1
fi
