#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ] || [ ! -f web/dist/index.html ]; then sh install.sh; fi
exec .venv/bin/python -B -m uvicorn mfg.api:app --host 127.0.0.1 --port 8765 --no-access-log --no-proxy-headers
