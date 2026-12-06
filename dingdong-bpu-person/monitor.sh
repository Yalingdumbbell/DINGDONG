#!/usr/bin/env bash
source "$(dirname -- "$0")/env.sh"
exec /usr/bin/python3 "$APP_DIR/monitor_person.py" "$@"
