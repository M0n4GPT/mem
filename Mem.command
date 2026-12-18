#!/bin/bash
set -eu
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")"
python="$HOME/MemPersonal/venv/bin/python"
if [ ! -x "$python" ]; then
    echo "MEM STOP SETUP · 请检查已有的 MemPersonal 安装。"
    exit 1
fi
exec "$python" -I -B scripts/mem_daily.py
