#!/usr/bin/env bash
set -eo pipefail
APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ -f /opt/tros/humble/setup.bash ]]; then
  source /opt/tros/humble/setup.bash
elif [[ -f /opt/tros/setup.bash ]]; then
  source /opt/tros/setup.bash
else
  echo "未找到 TROS 环境，请先确认 X5 安装的系统版本。" >&2
  exit 1
fi
unset DINGDONG_CAMERA_TIMESTAMP_FIXED
if [[ "${DINGDONG_SKIP_CAMERA_OVERLAY:-0}" != "1" && -f "$APP_DIR/camera_install/timestamp_fix.version" && -f "$APP_DIR/camera_install/share/ament_index/resource_index/packages/hobot_usb_cam" ]]; then
  export AMENT_PREFIX_PATH="$APP_DIR/camera_install:${AMENT_PREFIX_PATH:-}"
  export CMAKE_PREFIX_PATH="$APP_DIR/camera_install:${CMAKE_PREFIX_PATH:-}"
  export DINGDONG_CAMERA_TIMESTAMP_FIXED=1
fi
set -u
export PYTHONUNBUFFERED=1
