"""Read H60 raw encoder counters without arming or commanding motors."""
import argparse
import time
from dataclasses import dataclass

from h60_link.transport import SerialLink

VERSION, COUNTERS, PINS, TARGETS, PWM, TICK = range(0x30, 0x36)
EXPECTED_FLAGS = 0x3FF


def query(link, command):
    reply = link.request(command)
    if reply.status != 0:
        raise RuntimeError("H60 不支持本次查询，请先刷入编码器诊断版 HEX")
    if reply.mode != 0:
        raise RuntimeError("H60 仍在电脑控制模式，请先退出跟随和其他运动程序，再运行诊断")
    return reply.left, reply.right


def verify(link):
    if query(link, VERSION) != (0x4447, 1):
        raise RuntimeError("固件诊断标识不符，请确认刷入的是编码器诊断版 HEX")


def signed_delta(current, previous):
    return ((current - previous + 32768) & 0xFFFF) - 32768


@dataclass
class Snapshot:
    left: int
    right: int
    pins: int
    flags: int
    tick: int


def read_snapshot(link):
    left, right = query(link, COUNTERS)
    pins, flags = query(link, PINS)
    targets = query(link, TARGETS)
    pwm = query(link, PWM)
    low, high = query(link, TICK)
    if targets != (0, 0) or pwm != (0, 0):
        raise RuntimeError("检测到非零运动目标或 PWM，请先停止其他控制程序")
    return Snapshot(left & 0xFFFF, right & 0xFFFF, pins & 15,
                    flags & 0xFFFF, (low & 0xFFFF) | ((high & 0xFFFF) << 16))


def describe(current, previous):
    left = signed_delta(current.left, previous.left)
    right = signed_delta(current.right, previous.right)
    tick = (current.tick - previous.tick) & 0xFFFFFFFF
    a, b, c, d = ((current.pins >> index) & 1 for index in range(4))
    flags = "正常" if current.flags == EXPECTED_FLAGS else f"异常 0x{current.flags:03X}"
    return (f"计数 左 {current.left:5d} 右 {current.right:5d}  "
            f"本次变化 左 {left:+6d} 右 {right:+6d}  "
            f"引脚 左{a}{b} 右{c}{d}  定时器推进 {tick}ms  配置{flags}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="/dev/ttyACM0")
    parser.add_argument("--seconds", type=float, default=20)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 120:
        parser.error("seconds must be 1..120")
    link = None
    try:
        link = SerialLink(args.port)
        verify(link)
        previous = read_snapshot(link)
        print("已确认编码器诊断固件 v1。只读查询，不申请控制，不启动电机。", flush=True)
        print("请架空车轮，先缓慢转左轮，再缓慢转右轮，不要用力拧。", flush=True)
        deadline = time.monotonic() + args.seconds
        while time.monotonic() < deadline:
            time.sleep(0.25)
            current = read_snapshot(link)
            print(describe(current, previous), flush=True)
            previous = current
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(f"诊断停止 {exc}", flush=True)
        return 1
    finally:
        if link is not None:
            link.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
