"""Check configured eyes and H60 lighting without acquiring motor control."""
import argparse
from pathlib import Path
import time

from dingdong.expressions import load_config
from dingdong.eye_sync import rpc
from dingdong.lighting import COLOURS
from dingdong.transport import SerialLink


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="/dev/ttyACM0")
    parser.add_argument("--lamp-test", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    config = load_config(root / "eye_config.json")
    failures = []
    if len(config["devices"]) != 2:
        failures.append("双眼地址未配置为两个设备")
    for url in config["devices"]:
        try:
            result = rpc(url, "/api/clock")
            print("双眼协议 v2 可用", url, "boot_id", result.get("boot_id"))
        except Exception as exc:
            failures.append(f"双眼 {url} 未就绪：{exc}")
    link = None
    try:
        link = SerialLink(args.port)
        reply = link.ping()
        print("H60 响应", reply)
        if reply.status != 0:
            failures.append("H60 查询失败")
        for state in (("idle", "correct", "tracking", "idle") if args.lamp_test else ("idle",)):
            reply = link.set_rgb(COLOURS[state])
            print("灯光", state, COLOURS[state], "状态", reply.status)
            if reply.status != 0:
                failures.append("H60 未接受 RGB 指令，请检查是否烧录独立 remote 固件")
                break
            if args.lamp_test:
                time.sleep(1)
    except Exception as exc:
        failures.append(f"H60 检查失败：{exc}")
    finally:
        if link is not None:
            link.close()
    if failures:
        raise SystemExit("\n".join(failures))
    print("连接检查通过。双眼真实播放同步误差和灯光颜色仍需现场观察。")


if __name__ == "__main__":
    main()
