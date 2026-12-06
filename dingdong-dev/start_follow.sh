#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
export DINGDONG_DEV_SOURCE="$APP_DIR"
export PYTHONPATH="$HOME/animal-guide/.dialogue-deps:$HOME/tennis-guide/.deps${PYTHONPATH:+:$PYTHONPATH}"

# Retain the existing models, recordings and knowledge paths on this X5.
cd "$HOME/animal-guide"
exec python3 -u -c '
import os
import runpy
import sys

sys.path.insert(0, os.environ["DINGDONG_DEV_SOURCE"])
import dingdong
print("正在使用源码：", dingdong.__file__, flush=True)
print("正在初始化摄像头和语音。" +
      ("旅行演示模式，等待叮咚你好，出发台词播放完成后开启分类。" if "--tour" in sys.argv else
       "遥控演示模式，手柄移动与识图问答同时可用，说叮咚跳个舞时执行舞蹈。"
       if "--remote-demo" in sys.argv else "普通模式就绪后可说叮咚跟我走或叮咚跳个舞。"), flush=True)
runpy.run_module("dingdong.animal_dialogue", run_name="__main__")
' --model-zoo "$HOME/tennis-guide/rdk_model_zoo" \
  --mic "${DINGDONG_MIC:-plughw:CARD=Device_1,DEV=0}" \
  --audio-device "${DINGDONG_AUDIO_DEVICE:-plughw:CARD=Device,DEV=0}" \
  --h60-port "${DINGDONG_H60_PORT:-/dev/ttyACM0}" \
  --follow-config "$APP_DIR/follow_config.json" \
  --dance-config "$APP_DIR/dance_config.json" \
  --distance-config "$APP_DIR/ball_distance.json" \
  --eye-config "$APP_DIR/eye_config.json" \
  --tts-voice "${DINGDONG_TTS_VOICE:-tide}" "$@"
