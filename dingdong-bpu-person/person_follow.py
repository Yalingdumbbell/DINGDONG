"""BPU person following policy and acknowledged H60 control (no ROS imports)."""
from dataclasses import dataclass
import json
import math
from pathlib import Path

from h60_link.core import Pose


@dataclass(frozen=True)
class Config:
    forward_speed_mm_s: int = 40
    minimum_forward_mm_s: int = 30
    turn_speed_mm_s: int = 30
    acceleration_mm_s2: float = 80
    stop_width_ratio: float = 0.34
    resume_width_ratio: float = 0.30
    full_speed_width_ratio: float = 0.17
    center_deadband: float = 0.12
    stable_frames: int = 10
    message_timeout_seconds: float = 0.25
    max_frame_age_seconds: float = 0.35
    steering_sign: int = 1
    left_speed_scale: float = 1.0
    right_speed_scale: float = 1.0

    @classmethod
    def load(cls, path):
        return cls.from_values(json.loads(Path(path).read_text(encoding="utf-8")))

    @classmethod
    def from_values(cls, values):
        result = cls(**values)
        for value in vars(result).values():
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError("人体跟随参数必须是有限数值")
        for name in ("forward_speed_mm_s", "minimum_forward_mm_s", "turn_speed_mm_s", "stable_frames", "steering_sign"):
            if type(getattr(result, name)) is not int:
                raise ValueError(name + " 必须是整数")
        if not (1 <= result.minimum_forward_mm_s <= result.forward_speed_mm_s <= 60 and
                1 <= result.turn_speed_mm_s <= 60 and 1 <= result.acceleration_mm_s2 <= 200 and
                0 < result.full_speed_width_ratio < result.resume_width_ratio < result.stop_width_ratio <= 0.6 and
                0.02 <= result.center_deadband <= 0.4 and 4 <= result.stable_frames <= 60 and
                0.1 <= result.message_timeout_seconds <= 0.3 and
                0.1 <= result.max_frame_age_seconds <= 0.4 and result.steering_sign in (-1, 1) and
                0.7 <= result.left_speed_scale <= 1 and 0.7 <= result.right_speed_scale <= 1):
            raise ValueError("人体跟随参数超出低速测试范围")
        return result


class PersonFollower:
    def __init__(self, config, width=640, height=480, target_id=None):
        if width <= 0 or height <= 0 or (target_id is not None and target_id < 0):
            raise ValueError("图像尺寸和目标编号无效")
        self.config, self.width, self.height = config, width, height
        self.locked_id = target_id
        self.candidate = None
        self.matches = 0
        self.last_key = None
        self.received = -math.inf
        self.last_message = -math.inf
        self.rejection = None
        self.frame_age = math.inf
        self.box = None
        self.near = True
        self.left = self.right = 0.0
        self.last_tick = None
        self.status = "等待唯一人体，车轮保持停止"

    def invalid(self, reason):
        self.matches = 0
        self.candidate = None
        self.box = None
        self.left = self.right = 0.0
        self.near = True
        self.status = reason

    def observe(self, boxes, now, frame_key, frame_age):
        self.last_message = now
        if (not math.isfinite(frame_age) or not -0.05 <= frame_age <= self.config.max_frame_age_seconds):
            if not math.isfinite(frame_age):
                reason = "收到检测消息，但画面时间戳无效，停车"
            elif frame_age < -0.05:
                reason = f"收到检测消息，但画面时间戳超前 {-frame_age * 1000:.0f}ms，停车"
            else:
                reason = (f"收到检测消息，但画面时间戳年龄 {frame_age * 1000:.0f}ms，"
                          f"超过 {self.config.max_frame_age_seconds * 1000:.0f}ms，停车")
            self.rejection = reason
            self.invalid(reason)
            return
        if frame_key == self.last_key:
            return  # Repeated messages must not refresh target lifetime.
        if now - self.received > self.config.message_timeout_seconds:
            self.matches = 0
            self.candidate = None
        self.last_key, self.received = frame_key, now
        self.rejection = None
        self.frame_age = max(0, frame_age)
        valid = {}
        for track, (x, y, width, height) in boxes.items():
            if track < 0 or width < 20 or height < 40:
                continue
            if x < 0 or y < 0 or x >= self.width or y >= self.height:
                continue
            valid[track] = (x, y, min(width, self.width - x), min(height, self.height - y))
        if self.locked_id is None:
            if len(valid) != 1:
                self.invalid("等待唯一人体，检测到多人或未检测到人，停车")
                return
            track = next(iter(valid))
        else:
            track = self.locked_id
            if track not in valid:
                self.invalid(f"目标 ID {track} 丢失，停车，不切换到其他人")
                return
        self.matches = min(self.config.stable_frames, self.matches + 1) if self.candidate == track else 1
        self.candidate, self.box = track, valid[track]
        if self.matches >= self.config.stable_frames:
            self.locked_id = track

    def command(self, now):
        dt = min(0.1, max(0, now - self.last_tick)) if self.last_tick is not None else 0
        self.last_tick = now
        since = now - self.received
        if not 0 <= now - self.last_message <= self.config.message_timeout_seconds:
            self.invalid("检测消息超时，停车")
            return Pose(mask=0)
        if self.rejection is not None:
            self.invalid(self.rejection)
            return Pose(mask=0)
        if not 0 <= since <= self.config.message_timeout_seconds:
            self.invalid("重复帧或有效画面超时，停车")
            return Pose(mask=0)
        age = self.frame_age + since
        if age > self.config.max_frame_age_seconds:
            self.invalid("采集画面已过旧，停车")
            return Pose(mask=0)
        if self.box is None or self.matches < self.config.stable_frames:
            self.left = self.right = 0.0
            if self.box is not None:
                self.status = f"正在确认 ID {self.candidate}，{self.matches}/{self.config.stable_frames} 帧，停车"
            return Pose(mask=0)
        x, y, width, height = self.box
        size = width / self.width
        if size >= self.config.stop_width_ratio:
            self.near = True
        elif size <= self.config.resume_width_ratio:
            self.near = False
        if self.near:
            self.left = self.right = 0.0
            self.status = (f"ID {self.locked_id} 已靠近，保持停车，人体宽度占比 {size:.3f}，"
                           f"需退远到 {self.config.resume_width_ratio:.3f} 以下再前进")
            return Pose(mask=0)
        error = (x + width / 2 - self.width / 2) / (self.width / 2)
        if abs(error) > self.config.center_deadband:
            turn = self.config.turn_speed_mm_s * self.config.steering_sign * (1 if error > 0 else -1)
            left, right = turn, -turn
        elif x <= 1 or x + width >= self.width - 1:
            self.left = self.right = 0.0
            self.status = "人体横向被裁切，停车等待完整目标"
            return Pose(mask=0)
        else:
            fraction = min(1, (self.config.stop_width_ratio - size) /
                           (self.config.stop_width_ratio - self.config.full_speed_width_ratio))
            speed = max(self.config.minimum_forward_mm_s, round(self.config.forward_speed_mm_s * fraction))
            left = speed * self.config.left_speed_scale
            right = speed * self.config.right_speed_scale
        step = self.config.acceleration_mm_s2 * dt
        self.left += max(-step, min(step, left - self.left))
        self.right += max(-step, min(step, right - self.right))
        self.status = (f"跟随 ID {self.locked_id}，左轮 {round(self.left)}，右轮 {round(self.right)} mm/s，"
                       f"人体宽度占比 {size:.3f}，画面年龄 {age * 1000:.0f}ms")
        return Pose(round(self.left), round(self.right), mask=0)


class H60Control:
    def __init__(self, link):
        self.link = link
        self.owned = False

    def start(self):
        reply = self.link.arm()
        if reply.status != 0 or reply.mode != 1:
            raise RuntimeError("H60 拒绝控制申请，已停止人体跟随")
        self.owned = True
        self.tick(Pose(mask=0))

    def tick(self, pose):
        if not self.owned:
            raise RuntimeError("H60 控制权已失效，请重新启动跟随程序")
        reply = self.link.control(pose)
        if reply.status != 0 or reply.mode != 1:
            self.owned = False
            raise RuntimeError(f"H60 已退出控制，status={reply.status}, mode={reply.mode}，不自动重新申请")
        return reply

    def close(self):
        try:
            if self.owned:
                # CONTROL is rejected after manual takeover. Avoid STOP here,
                # which could otherwise interrupt subsequent manual driving.
                self.link.control(Pose(mask=0))
        except Exception:
            pass
        finally:
            self.owned = False
            self.link.close()


class ControlFeedback:
    """Separate planned wheel speed from MCU acknowledgement/encoder feedback."""
    def __init__(self):
        self.reply = None
        self.nonzero_since = None
        self.last_tick = None

    def record(self, pose, reply, now):
        if pose.left or pose.right:
            if self.nonzero_since is None or self.last_tick is None or now - self.last_tick > 0.25:
                self.nonzero_since = now
        else:
            self.nonzero_since = None
        self.last_tick, self.reply = now, reply

    def describe(self, now):
        if self.reply is None:
            return ""
        seconds = max(0, now - self.nonzero_since) if self.nonzero_since is not None else 0
        return (f"；H60 status={self.reply.status} mode={self.reply.mode}，"
                f"编码器反馈 左 {self.reply.left}，右 {self.reply.right} mm/s，"
                f"非零指令连续 {seconds:.2f} 秒")
