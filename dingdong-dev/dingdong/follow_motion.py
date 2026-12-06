"""Slow tennis following with exclusive H60 ownership and a vision deadline."""
import json
import math
from dataclasses import dataclass
from threading import Event, Lock, Thread
import time

from .core import Pose
from .transport import SerialLink


@dataclass(frozen=True)
class FollowConfig:
    forward_speed_mm_s: int = 60
    turn_speed_mm_s: int = 35
    acceleration_mm_s2: float = 80
    stop_size: float = 0.12
    full_speed_size: float = 0.05
    center_deadband: float = 0.12
    vision_timeout_seconds: float = 0.25
    nod_degrees: int = 4
    nod_seconds: float = 2.0

    @classmethod
    def load(cls, path=None):
        values = json.loads(path.read_text(encoding="utf-8")) if path else {}
        config = cls(**values)
        for name, value in vars(config).items():
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"Invalid follow parameter: {name}")
        for name in ("forward_speed_mm_s", "turn_speed_mm_s", "nod_degrees"):
            if type(getattr(config, name)) is not int:
                raise ValueError(f"{name} must be an integer")
        if not (1 <= config.forward_speed_mm_s <= 120 and
                1 <= config.turn_speed_mm_s <= 60 and
                1 <= config.acceleration_mm_s2 <= 200 and
                0 < config.full_speed_size < config.stop_size <= 0.5 and
                0.02 <= config.center_deadband <= 0.4 and
                0.1 <= config.vision_timeout_seconds <= 0.3 and
                0 <= config.nod_degrees <= 6 and 1 <= config.nod_seconds <= 4):
            raise ValueError("Follow parameters exceed gentle motion limits")
        return config


def wheel_target(error, size, config, distance_model=None):
    """Error is ball X relative to image centre, divided by half image width."""
    if not all(math.isfinite(value) for value in (error, size)) or size <= 0:
        return Pose(mask=0)
    if distance_model is not None:
        distance = distance_model.estimate(size)
        if distance is None or distance <= distance_model.stop_distance_mm or distance > distance_model.max_distance_mm:
            return Pose(mask=0)
        fraction = min(1, (distance - distance_model.stop_distance_mm) /
                       (distance_model.full_speed_distance_mm - distance_model.stop_distance_mm))
    else:
        if size >= config.stop_size:
            return Pose(mask=0)
        fraction = min(1, (config.stop_size - size) /
                       (config.stop_size - config.full_speed_size))
    if abs(error) > config.center_deadband:
        turn = config.turn_speed_mm_s if error > 0 else -config.turn_speed_mm_s
        return Pose(turn, -turn, mask=0)
    speed = round(config.forward_speed_mm_s * fraction)
    return Pose(speed, speed, mask=0)


class FollowMotion:
    """Only this thread touches the serial port. All clocks are monotonic."""
    def __init__(self, port, config, link_factory=SerialLink, log=print, distance_model=None,
                 remote_demo=False, enable_rgb=False):
        self.port, self.config = port, config
        self.link_factory, self.log = link_factory, log
        self.distance_model = distance_model
        self.remote_demo = remote_demo
        self.enable_rgb = enable_rgb
        self.rgb_colour = (255, 192, 80)
        self.last_rgb_colour = None
        self.next_rgb = 0.0
        self.rgb_supported = True
        self.dance_state = None
        self.lock = Lock()
        self.closed = Event()
        self.thread = None
        self.link = None
        self.enabled = self.following = False
        self.observation = None
        self.dance = None
        self.pending_dance = None
        self.last_frame = -math.inf
        self.last_control_loop = -math.inf
        self._dance_stage = None
        self.nod_start = None
        self.pitch_armed = False
        self.left = self.right = 0.0
        self.last_tick = None
        self.next_poll = 0.0
        self.blocked = False
        self.failed_token = None
        self.require_start = True
        self.status = "等待 H60，按 START 授权后说跟我走"
        if remote_demo:
            self.status = "遥控演示模式，识图和问答随时可用，说叮咚跳个舞时执行舞蹈"

    def start(self, *, require_start=True):
        if self.remote_demo:
            self.log(self.status, flush=True)
        self.require_start = require_start
        if not require_start and not self.remote_demo:
            try:
                self.link = self.link_factory(self.port)
                reply = self.link.arm()
                if reply.status != 0 or reply.mode != 1:
                    raise RuntimeError(f"H60 拒绝控制申请，status={reply.status}, mode={reply.mode}")
                reply = self.link.control(Pose(mask=0))
                if reply.status != 0 or reply.mode != 1:
                    raise RuntimeError("H60 已取消控制申请，请重启程序重试")
                self.enabled = True
                self.status = "H60 已就绪，说叮咚跟我走或叮咚跳个舞"
                self.log(self.status, flush=True)
            except Exception:
                if self.link is not None:
                    self.link.close()
                    self.link = None
                self.enabled = False
                raise
        self.thread = Thread(target=self._run, name="h60-follow", daemon=True)
        self.thread.start()

    def request_follow(self):
        with self.lock:
            if self.remote_demo:
                self.status = "遥控演示模式已禁用跟随，请用手柄移动，识图和问答随时可用"
                return False
            if not self.enabled:
                if self.require_start:
                    self.status = "请先单独按 START，授权后再说跟我走"
                else:
                    self.status = "H60 控制已中断，请重新启动程序后再发口令"
                return False
            self.following = True
            self._end_dance("舞蹈中断：切换为网球跟随")
            self.observation = None
            self.nod_start = None
            self.left = self.right = 0.0
            self.status = "正在找球，车轮保持停止"
            return True

    def request_dance(self, plan, quiet=False):
        with self.lock:
            if self.remote_demo and not self.enabled:
                if self.pending_dance is None:
                    self.pending_dance = plan
                    self.dance_state = "pending"
                    self.status = "准备跳舞，请保持手柄摇杆回中"
                return True
            if not self.enabled:
                if not quiet:
                    self.status = ("请先单独按 START，授权后再说跳个舞" if self.require_start
                                   else "H60 控制已中断，请重新启动程序后再发口令")
                return False
            if self.dance is not None:
                self.log("舞蹈正在进行，保持当前动作，忽略重复跳舞请求", flush=True)
                return True
            self.following = False
            self.observation = None
            self.left = self.right = 0.0
            self.dance = (plan, time.monotonic())
            self.dance_state = "running"
            self._dance_stage = None
            self.pitch_armed = True
            self.status = "开始跳舞，手柄可随时接管"
            self.log(f"舞蹈开始，总时长 {plan.duration:.2f} 秒", flush=True)
            return True

    def heartbeat(self, frame_time, *, control_time=None):
        with self.lock:
            self.last_frame = frame_time
            self.last_control_loop = frame_time if control_time is None else control_time

    def is_dancing(self):
        with self.lock:
            return self.dance is not None or self.pending_dance is not None

    def dance_outcome(self):
        with self.lock:
            return self.dance_state

    def set_light(self, colour):
        with self.lock:
            self.rgb_colour = tuple(colour)

    def _end_dance(self, message, *, completed=False):
        # Caller holds self.lock. Keep the reason visible even if status changes.
        if self.dance is not None or self.pending_dance is not None:
            self.log(message, flush=True)
            self.dance_state = "completed" if completed else "cancelled"
        self.dance = None
        self.pending_dance = None
        self._dance_stage = None

    def halt(self, reason="收到停止指令或切换功能"):
        with self.lock:
            self.following = False
            self._end_dance("舞蹈中断：" + reason)
            self.observation = None
            self.nod_start = None
            self.left = self.right = 0.0
            if self.enabled:
                self.status = ("舞蹈已取消，正在恢复手柄遥控，识图和问答继续工作" if self.remote_demo
                               else "已停止跟随，等待下一条口令")
            elif self.remote_demo:
                self.status = "手柄遥控中，识图和问答随时可用"

    def observe(self, observation, frame_time):
        with self.lock:
            self.observation = observation
            self.last_frame = frame_time

    def describe(self):
        with self.lock:
            return self.status

    def expression_event(self, now):
        with self.lock:
            if not self.enabled:
                return "idle" if self.remote_demo and not self.blocked else "error"
            if self.dance is not None:
                return "dance"
            if self.following:
                fresh = 0 <= now - self.last_frame <= self.config.vision_timeout_seconds
                return "follow" if fresh and self.observation is not None else "searching"
            return "idle"

    def _pose(self, now):
        dt = min(0.1, max(0, now - self.last_tick)) if self.last_tick is not None else 0
        self.last_tick = now
        fresh = 0 <= now - self.last_frame <= self.config.vision_timeout_seconds
        if self.dance is not None:
            # The fixed dance needs a responsive supervisor, not a fresh ball
            # capture timestamp. Keep the same deadline; never refresh it here.
            age = now - self.last_control_loop
            if not 0 <= age <= self.config.vision_timeout_seconds:
                self.status = f"舞蹈中断：主程序心跳超时，间隔 {age:.3f} 秒，请重新发出指令"
                self._end_dance(self.status)
                return Pose(mask=3)
            plan, start = self.dance
            pose, self.status = plan.sample(now - start)
            if pose is None:
                self._end_dance("舞蹈结束，全部动作已完成", completed=True)
                return Pose(mask=3)
            if self.status != self._dance_stage:
                self.log("舞蹈进度 " + self.status, flush=True)
                self._dance_stage = self.status
            return pose
        if not self.following or not fresh or self.observation is None:
            self.left = self.right = 0.0
            if self.following:
                self.status = "未看到稳定网球或画面超时，停车等待"
            return Pose(mask=int(self.pitch_armed))
        if self.nod_start is None:
            self.nod_start = now
        elapsed = now - self.nod_start
        if self.config.nod_degrees and elapsed < self.config.nod_seconds:
            # One slow nod, only while wheels are stopped and vision is fresh.
            pitch = round(self.config.nod_degrees *
                          math.sin(2 * math.pi * elapsed / self.config.nod_seconds))
            self.status = "已找到网球，轻轻点头后出发"
            self.pitch_armed = True
            return Pose(pitch=pitch, mask=1)
        target = wheel_target(*self.observation, self.config, self.distance_model)
        if target.left == target.right == 0:
            self.left = self.right = 0.0
            self.status = ("距离未标定或超出跟随范围，停车等待" if self.distance_model is not None
                           else "网球已靠近，停车等待")
            return Pose(mask=int(self.pitch_armed))
        step = self.config.acceleration_mm_s2 * dt
        self.left += max(-step, min(step, target.left - self.left))
        self.right += max(-step, min(step, target.right - self.right))
        self.status = f"跟随中 · 左轮 {round(self.left)}，右轮 {round(self.right)} mm/s"
        return Pose(round(self.left), round(self.right), mask=int(self.pitch_armed))

    def tick(self, now):
        with self.lock:
            if self.remote_demo:
                self._tick_remote(now)
                self._tick_rgb(now)
                return
            if not self.enabled:
                if not self.require_start:
                    return
                if now < self.next_poll:
                    return
                self.next_poll = now + 0.2
                if self.link is None:
                    self.link = self.link_factory(self.port)
                request = self.link.gamepad_request()
                if request.status != 0:
                    self.status = "H60 不支持 START 申请，请检查固件"
                    return
                if not request.pending:
                    self.blocked, self.failed_token = False, None
                    return
                if self.blocked or request.token == self.failed_token:
                    return
                reply = self.link.accept_request(request.token)
                if reply.status == 0 and reply.mode == 1:
                    self.enabled = True
                    self.following = False
                    self.failed_token = request.token
                    self.status = "START 授权成功，请说叮咚跟我走"
                    self.log(self.status, flush=True)
                    self.pitch_armed = False
                    self.link.control(Pose(mask=0))
                elif reply.status != 3:
                    self.failed_token = request.token
                return
            reply = self.link.control(self._pose(now))
            if reply.status != 0 or reply.mode != 1:
                self.enabled = self.following = False
                self._end_dance(f"舞蹈中断：H60 已退出控制，status={reply.status}，mode={reply.mode}")
                self.dance_state = "cancelled"
                self.left = self.right = 0.0
                self.observation = None
                self.status = ("H60 已退出上位机模式；请重新按 START 并说跟我走" if self.require_start
                               else "H60 控制已中断，动作已取消，请重新启动程序")
                self.log(self.status, flush=True)

    def _tick_remote(self, now):
        """Caller holds lock. Leave manual driving untouched outside a dance."""
        if not self.enabled:
            if self.pending_dance is None:
                return
            plan, self.pending_dance = self.pending_dance, None
            if self.link is None:
                self.link = self.link_factory(self.port)
            reply = self.link.arm()
            if reply.status != 0 or reply.mode != 1:
                self.dance_state = "failed"
                self.status = "跳舞申请未通过，请松开摇杆后重新说叮咚跳个舞"
                self.log(self.status, flush=True)
                return
            self.enabled = True
            self.blocked = False
            self.dance = (plan, now)
            self.dance_state = "running"
            self.pitch_armed = True
            self._dance_stage = None
            self.log(f"舞蹈开始，总时长 {plan.duration:.2f} 秒", flush=True)
        reply = self.link.control(self._pose(now))
        if reply.status != 0 or reply.mode != 1:
            self.enabled = self.following = False
            self._end_dance("舞蹈中断，H60 已交给手柄或拒绝控制")
            self.dance_state = "cancelled"
            self.status = "手柄遥控中，识图和问答继续工作，需要跳舞时重新说口令"
            self.log(self.status, flush=True)
            return
        if self.dance is None:
            # The zero pose was acknowledged while we still owned control.
            # STOP releases host mode; never send it after manual takeover.
            reply = self.link.stop()
            self.enabled = False
            self.pitch_armed = False
            if reply.status != 0 or reply.mode != 0:
                self.dance_state = "failed"
                raise RuntimeError("舞蹈已停止，但 H60 未确认恢复遥控")
            self.status = "已恢复手柄遥控，识图和问答继续工作"
            self.log(self.status, flush=True)

    def _tick_rgb(self, now):
        if (not self.enable_rgb or not self.rgb_supported or
                (now < self.next_rgb and self.rgb_colour == self.last_rgb_colour)):
            return
        self.next_rgb = now + 0.5
        if self.link is None:
            self.link = self.link_factory(self.port)
        try:
            reply = self.link.set_rgb(self.rgb_colour)
            if reply.status != 0:
                self.rgb_supported = False
                self.log("H60 未接受灯光指令，请烧录独立 remote 固件。运动控制继续使用原协议。", flush=True)
            else:
                self.last_rgb_colour = self.rgb_colour
        except Exception as exc:
            self.log(f"H60 灯光发送失败：{exc}", flush=True)

    def _run(self):
        while not self.closed.is_set():
            try:
                self.tick(time.monotonic())
            except Exception as exc:
                with self.lock:
                    self.enabled = self.following = False
                    self._end_dance("舞蹈中断：H60 通信异常 " + str(exc))
                    self.dance_state = "failed"
                    self.observation = None
                    self.left = self.right = 0.0
                    self.blocked = True
                    self.next_poll = time.monotonic() + 1
                    self.status = f"H60 通信异常，停止跟随：{exc}"
                    if self.link is not None:
                        try:
                            self.link.close()
                        except Exception:
                            pass
                        self.link = None
                self.log(self.status, flush=True)
            self.closed.wait(0.05)

    def close(self):
        self.closed.set()
        if self.thread is not None:
            self.thread.join()
        if self.link is not None:
            try:
                if self.enabled:
                    # CONTROL is rejected by the MCU after manual takeover.
                    # Release only after an ACK confirms host ownership.
                    reply = self.link.control(Pose(mask=int(self.pitch_armed)))
                    if self.remote_demo and reply.status == 0 and reply.mode == 1:
                        self.link.stop()
            except Exception:
                pass
            finally:
                self.link.close()
