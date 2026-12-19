#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
exec /bin/bash scripts/Mem-Mac.command --t10-setup
