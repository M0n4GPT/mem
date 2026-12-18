#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin"
if ! command -v python3 >/dev/null || ! python3 -I -B -S -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then
    echo "需要本机 Python 3.9+。未下载安装任何程序。"
    exit 2
fi
exec python3 -I -B -S scripts/t10_analyze.py --preview
