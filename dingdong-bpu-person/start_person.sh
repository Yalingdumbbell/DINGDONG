#!/usr/bin/env bash
source "$(dirname -- "$0")/env.sh"
camera="${DINGDONG_BPU_CAMERA:-/dev/video0}"
model="${DINGDONG_BPU_MODEL:-}"
for argument in "$@"; do
  case "$argument" in
    camera:=*) camera="${argument#camera:=}" ;;
    model_file:=*) model="${argument#model_file:=}" ;;
  esac
done
if [[ -n "$model" ]]; then
  export DINGDONG_BPU_MODEL="$model"
  /usr/bin/python3 "$APP_DIR/preflight.py" --camera "$camera" --model-file "$model"
else
  /usr/bin/python3 "$APP_DIR/preflight.py" --camera "$camera"
fi
echo "启动 BPU 人体检测和跟踪，不启动网页，不连接 H60。"
exec ros2 launch "$APP_DIR/person_bpu.launch.py" "camera:=$camera" "$@"
