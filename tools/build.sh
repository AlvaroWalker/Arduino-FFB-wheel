#!/usr/bin/env bash
# Linux/macOS wrapper:  ./tools/build.sh all [--promicro] [--zip build.zip]
set -euo pipefail
cd "$(dirname "$0")/.."
python3 tools/build.py "$@"
