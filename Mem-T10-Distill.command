#!/bin/bash
set -eu
umask 077
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")"
python="$HOME/MemPersonal/venv/bin/python"
if [ ! -x "$python" ]; then
    echo "T10-DISTILL STOP SETUP · 未找到 T10 专用安装，请核对 Setup 是否显示 READY。"
    exit 1
fi
exec "$python" -I -B scripts/t10_distill.py
