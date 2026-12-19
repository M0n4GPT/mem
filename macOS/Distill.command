#!/bin/bash
set -eu
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")/.."
python="$HOME/MemPersonal/venv/bin/python"
if [ ! -x "$python" ]; then
    echo "Setup required. Check your MemPersonal installation."
    exit 1
fi
exec "$python" -I -B scripts/t10_distill.py
