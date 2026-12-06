"""Set only straight-driving wheel scales; preserve the other site settings."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from shutil import copyfile
import tempfile

from person_follow import Config


def update(path, left, right):
    data = json.loads(path.read_text(encoding="utf-8"))
    data["left_speed_scale"], data["right_speed_scale"] = left, right
    Config.from_values(data)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = path.with_name(path.name + ".before_trim_" + stamp)
    copyfile(path, backup)
    fd, temporary = tempfile.mkstemp(prefix=".drive-trim-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("person_follow_config.json"))
    parser.add_argument("--left", type=float, required=True)
    parser.add_argument("--right", type=float, required=True)
    args = parser.parse_args()
    try:
        backup = update(args.config, args.left, args.right)
    except (OSError, ValueError, TypeError) as exc:
        parser.exit(1, "调整失败：" + str(exc) + "\n")
    print(f"直行补偿已保存，左轮 {args.left:.3f}，右轮 {args.right:.3f}。重启跟随生效。")
    print("原参数备份：", backup)


if __name__ == "__main__":
    main()
