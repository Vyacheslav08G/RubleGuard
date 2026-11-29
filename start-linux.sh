#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8
if command -v python3.12 >/dev/null 2>&1; then
    exec python3.12 launch.py "$@"
fi
exec python3 launch.py "$@"
