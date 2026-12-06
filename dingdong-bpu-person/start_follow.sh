#!/usr/bin/env bash
set -euo pipefail
APP_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
exec /usr/bin/python3 "$APP_DIR/run_person.py" --follow "$@"
