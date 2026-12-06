"""Deployment helpers and read-only metrics for the official BPU detector."""
import ast
import math
from pathlib import Path


PACKAGES = ("mono2d_body_detection", "hobot_usb_cam", "hobot_codec", "hobot_shm", "ai_msgs")
TOPIC = "/dingdong/bpu/persons"


def source_age(message, now_ns):
    stamp = message.header.stamp
    source_ns = int(stamp.sec) * 1_000_000_000 + int(stamp.nanosec)
    return (now_ns - source_ns) / 1_000_000_000 if source_ns > 0 else float("inf")


def literal_default(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Call):
        for keyword in node.keywords:
            if keyword.arg == "text":
                return literal_default(keyword.value)
    return None


def model_default(launch_file):
    try:
        tree = ast.parse(launch_file.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return None
    for call in ast.walk(tree):
        if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or
                call.func.id != "DeclareLaunchArgument" or not call.args or
                literal_default(call.args[0]) != "kps_model_file_name"):
            continue
        for keyword in call.keywords:
            if keyword.arg == "default_value":
                return literal_default(keyword.value)
    return None


def find_model(prefix, share):
    prefix, share = Path(prefix), Path(share)
    relative = model_default(share / "launch/mono2d_body_detection.launch.py")
    roots = [prefix / "lib/mono2d_body_detection", share]
    if relative:
        for root in roots:
            candidate = root / relative
            if candidate.is_file():
                return candidate.resolve()
    candidates = set()
    for root in roots:
        for suffix in (".bin", ".hbm"):
            candidates.update(p.resolve() for p in (root / "config").glob("*body_head_face_hand*960x544*" + suffix))
    if len(candidates) == 1:
        return next(iter(candidates))
    if len(candidates) > 1:
        raise ValueError("发现多个模型，请用 model_file:=绝对路径 指定与当前 X5 软件配套的模型")
    raise FileNotFoundError("未找到已安装的人体 BPU 模型，请检查 mono2d_body_detection 的 config 目录")


def body_boxes(message):
    # Body/head/hand targets may share IDs. Only body ROIs count as persons.
    boxes = {}
    for target in message.targets:
        for roi in target.rois:
            if roi.type != "body":
                continue
            rect = roi.rect
            if rect.width <= 0 or rect.height <= 0:
                continue
            boxes[int(target.track_id)] = (int(rect.x_offset), int(rect.y_offset),
                                          int(rect.width), int(rect.height))
    return boxes


class Metrics:
    def __init__(self, now):
        self.started = now
        self.image_count = self.detection_count = 0
        self.latest = {}
        self.last_detection = None
        self.inference = []
        self.image_ages = []
        self.detection_ages = []

    def image(self, frame_age=None):
        self.image_count += 1
        if frame_age is not None and math.isfinite(frame_age):
            self.image_ages.append(frame_age)

    def detection(self, message, now, frame_age=None):
        self.detection_count += 1
        self.latest = body_boxes(message)
        self.last_detection = now
        if frame_age is not None and math.isfinite(frame_age):
            self.detection_ages.append(frame_age)
        for perf in message.perfs:
            value = float(perf.time_ms_duration)
            if "infer" in perf.type and math.isfinite(value) and value >= 0:
                self.inference.append(value)

    def report(self, now):
        elapsed = max(0.001, now - self.started)
        fresh = self.last_detection is not None and 0 <= now - self.last_detection <= 1.0
        boxes = self.latest if fresh else {}
        targets = "; ".join(f"ID {track}: 框 {box}" for track, box in sorted(boxes.items())) or "未检测到人体"
        infer = (f"，平均 BPU 推理 {sum(self.inference) / len(self.inference):.1f}ms"
                 if self.inference else "")
        text = (f"相机消息 {self.image_count / elapsed:.1f} 帧/秒，"
                f"检测输出 {self.detection_count / elapsed:.1f} 帧/秒，人体 {len(boxes)} 个{infer}；{targets}")
        if not fresh:
            text += "；等待新检测消息"
        if self.image_ages:
            text += f"；相机时间戳年龄 {1000 * sum(self.image_ages) / len(self.image_ages):.0f}ms"
        if self.detection_ages:
            text += f"；检测画面时间戳年龄 {1000 * sum(self.detection_ages) / len(self.detection_ages):.0f}ms"
        self.started = now
        self.image_count = self.detection_count = 0
        self.inference = []
        self.image_ages = []
        self.detection_ages = []
        return text
