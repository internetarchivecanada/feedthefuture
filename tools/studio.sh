#!/bin/bash
# tools/studio.sh copy | build | status      (runs the data jobs in the service dir on the studio; not a deploy)
set -euo pipefail
HOST=${FTF_HOST:-studioj}
DIR=${FTF_DIR:-/opt/services/feedthefuture}
PY="cd $DIR && { [ -x .venv/bin/python ] || /opt/homebrew/bin/python3.12 -m venv .venv; } && .venv/bin/pip -q install -r requirements.txt && .venv/bin/python"
case "${1:-}" in
  copy)   ssh "$HOST" "$PY -m ftf.copy run" ;;
  build)  ssh "$HOST" "$PY -m ftf.build" ;;
  status) ssh "$HOST" "$PY -m ftf.copy status" ;;
  *) echo "usage: $0 copy|build|status"; exit 1 ;;
esac
