#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PYTHONUTF8=1
if command -v uv >/dev/null; then
    if [ ! -x .venv/bin/python ]; then uv venv --python "${MFG_PYTHON:-python3.12}" .venv; fi
    uv pip install --python .venv/bin/python -r requirements.lock
else
    if [ ! -x .venv/bin/python ]; then "${MFG_PYTHON:-python3.12}" -m venv .venv; fi
    .venv/bin/python -m pip install -r requirements.lock
fi
cd web
npm ci --no-fund --no-audit
npm run check
npm run build
