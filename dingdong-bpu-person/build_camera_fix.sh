#!/usr/bin/env bash
set -eo pipefail
export DINGDONG_SKIP_CAMERA_OVERLAY=1
source "$(dirname -- "$0")/env.sh"
unset DINGDONG_SKIP_CAMERA_OVERLAY
cd "$APP_DIR"
for tool in cmake c++; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "缺少编译工具 $tool，请把完整输出发来。当前系统相机驱动未被修改。" >&2
    exit 1
  fi
done
base_prefix="$(ros2 pkg prefix hobot_usb_cam)"
if [[ -d "$base_prefix/lib/hobot_usb_cam/config" ]]; then
  mkdir -p "$APP_DIR/camera_src/hobot_usb_cam/config"
  cp -a "$base_prefix/lib/hobot_usb_cam/config/." "$APP_DIR/camera_src/hobot_usb_cam/config/"
fi
/usr/bin/python3 - <<'PY'
from hashlib import sha256
import json
from pathlib import Path
record = json.loads(Path('CAMERA_FIX_SOURCE.json').read_text())
header = Path('camera_src/hobot_usb_cam/include/hobot_usb_cam/utils.hpp')
if sha256(header.read_bytes()).hexdigest() != record['patched_header_sha256']:
    raise SystemExit('时间戳修复源码校验失败，请重新上传更新包')
PY
echo "仅编译当前目录中的相机修复版本，不修改 /opt/tros。首次编译需要等待一段时间。"
export CMAKE_BUILD_PARALLEL_LEVEL=2
export MAKEFLAGS=-j2
prefixes="${AMENT_PREFIX_PATH//:/;}"
if [[ -n "${CMAKE_PREFIX_PATH:-}" ]]; then
  prefixes="$prefixes;${CMAKE_PREFIX_PATH//:/;}"
fi
cmake -S "$APP_DIR/camera_src/hobot_usb_cam" -B "$APP_DIR/camera_build" \
  -DCMAKE_INSTALL_PREFIX="$APP_DIR/camera_install" \
  -DCMAKE_PREFIX_PATH="$prefixes" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
cmake --build "$APP_DIR/camera_build" --parallel 2
cmake --install "$APP_DIR/camera_build"
test -f "$APP_DIR/camera_install/share/ament_index/resource_index/packages/hobot_usb_cam"
printf '%s\n' 'epoch microseconds fix v1' > "$APP_DIR/camera_install/timestamp_fix.version"
echo "相机时间戳修复已编译，无需 colcon。重新执行 bash start_follow.sh --dry-run 即会使用独立修复版本。"
