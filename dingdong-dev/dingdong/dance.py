"""Configurable timed dance, shared by the voice controller and bench CLI."""
import argparse
import json
import math
from pathlib import Path
import time

from .core import Pose


class Dance:
    def __init__(self, config, stage=None):
        if (not isinstance(config, dict) or set(config) not in ({"stages"}, {"stages", "sequence"}) or
                not isinstance(config["stages"], list) or len(config["stages"]) != 4):
            raise ValueError("Dance config requires exactly four stages")
        definitions = {}
        for index, item in enumerate(config["stages"], 1):
            expected = {"name", "repeat", "pause_seconds", "ramp_seconds",
                        "yaw_degrees", "head_period_seconds", "pitch_degrees", "moves"}
            if not isinstance(item, dict) or set(item) != expected or not isinstance(item["name"], str):
                raise ValueError(f"Invalid fields in dance stage {index}")
            self.number(item["repeat"], 1, 10, integer=True)
            self.number(item["pause_seconds"], 0, 2)
            self.number(item["ramp_seconds"], 0.05, 2)
            self.number(item["yaw_degrees"], 0, 60, integer=True)
            self.number(item["pitch_degrees"], -20, 20, integer=True)
            self.number(item["head_period_seconds"], 0.3, 10)
            if not isinstance(item["moves"], list) or not 1 <= len(item["moves"]) <= 8:
                raise ValueError("Each stage requires 1..8 moves")
            for move in item["moves"]:
                if not isinstance(move, dict) or set(move) != {"left_mm_s", "right_mm_s", "seconds"}:
                    raise ValueError("Invalid move fields")
                self.number(move["left_mm_s"], -120, 120, integer=True)
                self.number(move["right_mm_s"], -120, 120, integer=True)
                self.number(move["seconds"], 0.1, 30)
            duration = item["repeat"] * sum(
                move["seconds"] + item["pause_seconds"] for move in item["moves"])
            definitions[index] = (index, item, duration)
        sequence = config.get("sequence", [1, 2, 3, 4])
        if (not isinstance(sequence, list) or not 1 <= len(sequence) <= 16 or
                any(type(index) is not int or index not in definitions for index in sequence)):
            raise ValueError("Dance sequence must contain stage numbers 1..4")
        if stage is not None and (type(stage) is not int or stage not in definitions):
            raise ValueError("Select a stage from 1 to 4")
        self.stages = [definitions[index] for index in (sequence if stage is None else [stage])]
        self.duration = sum(duration for _, _, duration in self.stages)
        if self.duration > 180:
            raise ValueError("Dance exceeds 180 seconds")

    @staticmethod
    def number(value, lower, upper, integer=False):
        if (type(value) not in (int, float) or not math.isfinite(value) or
                not lower <= value <= upper or (integer and type(value) is not int)):
            raise ValueError(f"Dance parameter {value!r} outside {lower}..{upper}")

    @classmethod
    def load(cls, path, stage=None):
        return cls(json.loads(Path(path).read_text(encoding="utf-8")), stage)

    def sample(self, elapsed):
        if elapsed < 0 or elapsed >= self.duration:
            return None, "舞蹈结束"
        for index, item, duration in self.stages:
            if elapsed >= duration:
                elapsed -= duration
                continue
            ramp = item["ramp_seconds"]
            envelope = min(1, elapsed / ramp, (duration - elapsed) / ramp)
            yaw = round(item["yaw_degrees"] * envelope *
                        math.sin(2 * math.pi * elapsed / item["head_period_seconds"]))
            cycle = sum(move["seconds"] + item["pause_seconds"] for move in item["moves"])
            local = elapsed % cycle
            for move in item["moves"]:
                slot = move["seconds"] + item["pause_seconds"]
                if local >= slot:
                    local -= slot
                    continue
                factor = max(0, min(1, local / ramp, (move["seconds"] - local) / ramp))
                return Pose(round(move["left_mm_s"] * factor),
                            round(move["right_mm_s"] * factor),
                            item["pitch_degrees"], yaw, mask=3), f"第{index}段 · {item['name']}"
        return None, "舞蹈结束"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("dance_config.json"))
    parser.add_argument("--port", default="/dev/ttyACM0")
    parser.add_argument("--stage", type=int, choices=range(1, 5), help="Only execute one stage")
    parser.add_argument("--run", action="store_true", help="Connect H60 and execute the selected dance once")
    args = parser.parse_args()
    plan = Dance.load(args.config, args.stage)
    for index, item, duration in plan.stages:
        print(f"第{index}段 {item['name']} · {duration:.2f}秒 · 重复{item['repeat']}次")
    print(f"总时长 {plan.duration:.2f} 秒", flush=True)
    if not args.run:
        return
    from .follow_motion import FollowConfig, FollowMotion

    motion = FollowMotion(args.port, FollowConfig())
    try:
        motion.start(require_start=False)
        motion.heartbeat(time.monotonic())
        if not motion.request_dance(plan):
            raise RuntimeError(motion.describe())
        print("开始本次舞蹈，Ctrl+C 可停止。", flush=True)
        previous = None
        while not motion.closed.wait(0.05):
            motion.heartbeat(time.monotonic())
            with motion.lock:
                active = motion.dance is not None
                status = motion.status
            if status != previous:
                print(status, flush=True)
                previous = status
            if not active:
                break
    except KeyboardInterrupt:
        pass
    finally:
        motion.close()


if __name__ == "__main__":
    main()
