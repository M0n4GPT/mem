#!/bin/bash
set -eu
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")/.."
python="$HOME/MemPersonal/venv/bin/python"
if [ ! -x "$python" ]; then
    echo "Setup required. Run Setup and look for READY."
    exit 1
fi
exec "$python" -I -B scripts/t10_full.py catalog
