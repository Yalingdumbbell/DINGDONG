#!/usr/bin/env bash
source "$(dirname -- "$0")/env.sh"
exec /usr/bin/python3 "$APP_DIR/follow_person_node.py" "$@"
