#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT HUP INT TERM
${CC:-clang} -std=c99 -Wall -Wextra -Werror -fsanitize=address,undefined \
  -Itests/stubs -IDriver -IDriver/ax_gamepad -IRobot \
  tests/test_gamepad.c Driver/ax_gamepad/ax_gamepad.c -o "$work/test_gamepad"
"$work/test_gamepad"
