"""Prepare an existing remote installation without overwriting tuned motion."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys

from apply_eye_sync import configure


def prepare(root, previous):
    root, previous = Path(root), Path(previous)
    for name in ("dance_config.json", "follow_config.json", "ball_distance.json"):
        target = root / name
        if target.exists():
            print("保留已有配置", target)
            continue
        source = previous / name
        if not source.is_file():
            source = root / "defaults" / name
        if source.is_file():
            shutil.copyfile(source, target)
            print("补充缺失配置", target, "来源", source)
    eyes = root / "eye_config.json"
    if not eyes.exists() and (previous / eyes.name).is_file():
        shutil.copyfile(previous / eyes.name, eyes)
    if eyes.exists():
        expected = ["http://10.47.81.173", "http://10.47.81.52"]
        if json.loads(eyes.read_text(encoding="utf-8")).get("devices") != expected:
            backup = eyes.with_name("eye_config.before-tour-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json")
            shutil.copyfile(eyes, backup)
            print("双眼配置备份", backup)
    print("双眼地址已设置", configure(root))
    env = root / "tour.env"
    if not env.exists():
        env.write_text('DINGDONG_MIC="plughw:CARD=Device_1,DEV=0"\n'
                       'DINGDONG_AUDIO_DEVICE="plughw:CARD=Device,DEV=0"\n'
                       'DINGDONG_H60_PORT="/dev/ttyACM0"\n'
                       'DINGDONG_TTS_ENGINE="deepseek"\nDINGDONG_TTS_VOICE="tide"\n', encoding="utf-8")
    if not (root / "dance_config.json").is_file():
        raise ValueError("缺少 dance_config.json，请从原完整交互目录复制已调好的配置")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, default=Path.home() / "dingdong_dance_20261206")
    parser.add_argument("--cache-voice", action="store_true")
    parser.add_argument("--install-reference", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    prepare(root, args.previous)
    if args.install_reference:
        subprocess.run([sys.executable, str(root / "check_oriental_pearl.py"), "--install-reference"], check=True)
    if args.cache_voice:
        from dingdong.tour_audio import cached_audio, PHRASES
        for phrase in PHRASES:
            cached_audio(phrase, "tide", Path.home() / ".cache/dingdong/tour-voice")
            print("Tide 固定台词已缓存", phrase)
    print("准备完成。手动测试 bash start_tour.sh，通过后再安装开机服务。")


if __name__ == "__main__":
    main()
