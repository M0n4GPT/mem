#!/bin/bash
# Run only the T7 checks, never the GitHub/account setup flow.
set -eu
cd "$(dirname "$0")"
exec /bin/bash scripts/Mem-Mac.command --t7
