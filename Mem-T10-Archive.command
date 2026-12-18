#!/bin/bash
set -eu
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")"
python="$HOME/MemPersonal/venv/bin/python"
if [ ! -x "$python" ]; then
    echo "T10-FULL STOP SETUP · 请检查 Setup 是否显示 READY。"
    exit 1
fi
exec "$python" -I -B scripts/t10_full.py archive
