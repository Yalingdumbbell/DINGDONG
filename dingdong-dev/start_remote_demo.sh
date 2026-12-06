#!/usr/bin/env bash
set -euo pipefail
APP_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
exec bash "$APP_DIR/start_follow.sh" --remote-demo --preview "$@"
