#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")/.."
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin"
if ! command -v python3 >/dev/null || ! python3 -I -B -S -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    echo "Python 3.11 or newer is required. Nothing was downloaded."
    exit 2
fi
exec python3 -I -B -S scripts/t10_analyze.py --preview
