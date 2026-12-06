#!/usr/bin/env bash
set -euo pipefail
APP_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
if [[ -f "$APP_DIR/tour.env" ]]; then
  set -a
  source "$APP_DIR/tour.env"
  set +a
fi
exec bash "$APP_DIR/start_follow.sh" --remote-demo --tour --h60-rgb --preview "$@"
