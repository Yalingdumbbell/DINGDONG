"""Voice-triggered animal guide with a loopback-only browser preview."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html import escape
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import re
import subprocess
from threading import Event, Lock, Thread
import time

import cv2
import numpy as np

from .animal_guide import SUBJECTS, ANIMALS, Classifier, display_label, recording_for, animal_square
from .knowledge import DEFAULT_KEY, Knowledge, load_key, UNAVAILABLE
from .follow_motion import FollowConfig, FollowMotion
from .dance import Dance
from .ball_distance import BallDistance, select_candidates
from .lighting import LightState
from .speech import Commentary
from .expressions import Expressions, load_config as load_eye_config
from .tennis_tracking import create_tracker, detect_tennis_balls, draw_tracks, snapshot_track
from .tour import TourFlow, fixed_command
from .lighting import COLOURS
from .tour_audio import TourCommentary


STOP = ("停下来", "停一下", "停止跟踪", "别跟了", "停止跟随", "停止跳舞", "别跳了", "结束跳舞")
UNKNOWN = "我还没看清。请把动物图片放到镜头中间，再问我一次。"
PAGE = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>@TITLE@</title>
<style>
body{margin:0;background:#f4f6ef;color:#203329;font:18px system-ui,sans-serif}
main{max-width:760px;margin:auto;padding:24px} h1{margin:0 0 12px}
img{display:block;width:100%;aspect-ratio:4/3;object-fit:contain;background:#172820;border-radius:12px}
p{margin:12px 0} #status{font-weight:700} #answer{min-height:2em}
</style>
<main><h1>@TITLE@</h1><p>@PROMPT@</p>
<img alt="X5 摄像头实时画面"><p id="status">正在连接摄像头…</p><p id="answer"></p>
<p id="source"></p><p id="eyes"></p><button id="read" hidden>朗读资料回答</button></main>
<script>
const image=document.querySelector('img'), statusLine=document.querySelector('#status');
const answer=document.querySelector('#answer');
const sourceLine=document.querySelector('#source'), read=document.querySelector('#read');
read.onclick=()=>{
  const voice=new SpeechSynthesisUtterance(answer.textContent);
  voice.lang='zh-CN';
  voice.rate=0.9;
  speechSynthesis.cancel();
  speechSynthesis.speak(voice);
};
async function refresh(){
  try {
    const response=await fetch('/state',{cache:'no-store'});
    const {status, text, frame, source, eyes}=await response.json();
    document.querySelector('#eyes').textContent=Object.entries(eyes||{}).map(([url,s])=>
      url+' '+(s.online?(s.synchronized?'时间已同步':'等待同步')+' · '+s.emotion+
        (s.period_ms?' · 周期 '+s.period_ms+'ms':'')+(s.clock_error_ms!==undefined?' · 校时误差估计 '+s.clock_error_ms+'ms':''):
        '未连接或素材不可用 · '+s.error)).join(' / ');
    statusLine.textContent=status; answer.textContent=text;
    sourceLine.textContent=source ? '资料来源 · '+source : '';
    read.hidden=!source || !('speechSynthesis' in window);
    if(frame) image.src='/frame?'+frame;
  } catch { statusLine.textContent='连接中断，正在重试…'; }
  setTimeout(refresh,250);
}
refresh();
</script></html>"""


def is_image_request(text):
    normalized = re.sub(r"[\s，。？！、]", "", text)
    # Allow bounded deictic/copula repetitions from ASR, without consuming
    # animal names or open-ended knowledge questions as visual requests.
    return re.fullmatch(r"(?:叮咚|丁冬|京东|今冬|dingdong|dindong)?(?:请你|请|帮我|请问|你看看)?"
                        r"(?:(?:(?:这|那)(?:个|只)?|就是|是|一只|一个|一种){0,4}什么(?:动物|小动物|建筑|塔)|"
                        r"这是什么|看看这个|我们到了|"
                        r"(?:(?:这|那)(?:个|里)?|就是|是){0,4}(?:哪里|哪儿|什么地方|什么景点|什么地标)(?:那样|哪样)?|"
                        r"(?:看看?|看一下|识别(?:一下)?|认一下)(?:这|那)?(?:一)?(?:张|幅)?(?:照片|图片|图)|"
                        r"(?:这|那)(?:张|幅)?(?:照片|图片|图)(?:上|里|里面)?(?:的)?(?:是|有)?什么(?:动物|建筑|塔)?|"
                        r"(?:这|那|一)?张照片)"
                        r"(?:呀|啊|呢|吗|吧){0,3}", normalized.lower()) is not None


def confirmation_count(subject):
    return 2 if subject in SUBJECTS else 4


def voice_command(text, *, tour=False):
    normalized = re.sub(r"[\s，。？！、]", "", text)
    stops = "|".join(re.escape(command) for command in STOP)
    if re.fullmatch(r"(?:叮咚|丁冬|京东|dingdong|dindong)?(?:请你|请|你先|快|现在)?"
                    r"(?:跟我走|跟着我)?(?:" + stops + r")(?:吧|呀|啊|好吗)?", normalized.lower()):
        return "stop"
    if tour:
        fixed = fixed_command(text)
        if fixed:
            return fixed
    if re.fullmatch(r"(?:叮咚|丁冬|京东|dingdong|dindong)?(?:请|请你)?(?:跳个舞|跳支舞|开始跳舞|跳舞)(?:吧|呀|一下|好吗)?", normalized.lower()):
        return "dance"
    # Observed ASR substitution. Require the wake word and the complete short
    # command; never infer motor commands from an arbitrary question or LLM.
    if re.fullmatch(r"(?:叮咚|丁冬|京东|dingdong|dindong)(?:请你|请)?跳个我(?:吧|呀|一下|好吗)?", normalized.lower()):
        return "dance"
    if re.fullmatch(r"(?:叮咚|丁冬|京东|dingdong|dindong)?(?:我们去下一个景点吧)?(?:请你|请|现在|继续)?"
                    r"(?:跟着我|跟我走|跟随我|继续跟球|跟着球|跟踪网球)(?:吧|呀|一下|好吗|好不好)?", normalized.lower()):
        return "follow"
    if is_image_request(normalized):
        return "animal"
    if normalized:
        return "knowledge"
    return None


class DanceSpeechGate:
    """Hold one ordinary question until the dance ends; stop always wins."""
    def __init__(self, log=print):
        self.pending = None
        self.log = log

    def route(self, command, question, *, dancing, ready=True):
        if command == "stop":
            self.pending = None
            return command, question
        if dancing and command == "dance":
            self.log("舞蹈正在进行，保持当前动作，忽略重复跳舞口令", flush=True)
            return None, ""
        if dancing and command == "knowledge":
            self.pending = question
            self.log("舞蹈进行中，已暂存问题，结束后回答；说叮咚停一下可中止动作", flush=True)
            return None, ""
        if command in ("dance", "follow", "animal", "knowledge"):
            self.pending = None
        elif command is None and self.pending is not None and not dancing and ready:
            question, self.pending = self.pending, None
            return "knowledge", question
        return command, question


class Preview:
    def __init__(self, eyes=None, *, enabled=True):
        self.eyes = eyes
        self.enabled = enabled
        self.lock = Lock()
        self.frame = b""
        self.number = 0
        self.state = ("等待提问", "")
        self.source = ""

    def set_state(self, status, text="", source=""):
        with self.lock:
            self.state = status, text
            self.source = source

    def update_frame(self, frame):
        if not self.enabled:
            return
        ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 78])
        if ok:
            with self.lock:
                self.frame = jpeg.tobytes()
                self.number += 1

    def handler(self, title="叮咚语音对话", prompt="可以直接提问或聊天。说“看看这个”可以识别镜头前的图片。"):
        preview = self
        page = PAGE.replace("@TITLE@", escape(title)).replace("@PROMPT@", escape(prompt)).encode()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?", 1)[0]
                with preview.lock:
                    if path == "/":
                        content_type, body = "text/html; charset=utf-8", page
                    elif path == "/frame" and preview.frame:
                        content_type, body = "image/jpeg", preview.frame
                    elif path == "/state":
                        status, text = preview.state
                        content_type = "application/json"
                        body = json.dumps(dict(status=status, text=text, frame=preview.number, source=preview.source,
                            eyes=preview.eyes.snapshot() if preview.eyes else {})).encode()
                    else:
                        self.send_error(404)
                        return
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, *_args):
                pass

        return Handler


def start_preview(preview, port, tracking=False, continuous=False, tour=False):
    if not preview.enabled:
        print("无预览模式：已关闭网页服务、JPEG 编码和画面标注。", flush=True)
        return None
    handler = preview.handler(
        "叮咚上海旅行",
        "先说“叮咚你好”，再说“我们今天逛逛上海吧”。出发后遥控移动，说“这是什么动物”识图，说“谢谢叮咚”前往下一站，最后说“叮咚跳个舞吧”。",
    ) if tour else preview.handler(
        "叮咚遥控与连续识图",
        "已开启连续分类，画面下方显示类别、分数和确认进度。连续确认后可以直接追问，说“看看这个”可重新识图并介绍。",
    ) if continuous else preview.handler(
        "叮咚语音对话与跟随",
        "可以直接提问或聊天。说“叮咚跟我走”跟随网球，说“看看这个”识图，说“停一下”停车。",
    ) if tracking else preview.handler()
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    try:
        Thread(target=server.serve_forever, daemon=True).start()
    except Exception:
        server.server_close()
        raise
    print(f"Preview ready on X5 loopback port {port}.", flush=True)
    return server


class LoopPerformance:
    """Low-cost camera-loop measurements; no frame copies or network work."""
    def __init__(self, interval=5.0, log=print):
        self.interval, self.log = interval, log
        self.start = None
        self.count = 0
        self.read_seconds = self.process_seconds = 0.0

    def record(self, start, captured, finished):
        if self.start is None:
            self.start = start
        self.count += 1
        self.read_seconds += captured - start
        self.process_seconds += finished - captured
        elapsed = finished - self.start
        if elapsed >= self.interval:
            self.log(f"相机循环 {self.count / elapsed:.1f} 帧/秒，"
                     f"平均读取 {1000 * self.read_seconds / self.count:.1f}ms，"
                     f"平均处理 {1000 * self.process_seconds / self.count:.1f}ms", flush=True)
            self.start = None
            self.count = 0
            self.read_seconds = self.process_seconds = 0.0


def listen(recorder, recognizer, commands, stopped, paused, eyes=None, tour=False,
           flow=None, script_recognizer=None):
    next_audio_log = 0.0
    active = recognizer
    previous_grammar = None
    while not stopped.is_set():
        samples = recorder.stdout.read(3200)
        if not samples:
            print("麦克风录音已结束，请检查 arecord 报错和录音设备。", flush=True)
            stopped.set()
            break
        now = time.monotonic()
        if now >= next_audio_log:
            pcm = np.frombuffer(samples[:len(samples) // 2 * 2], dtype=np.int16).astype(np.float32)
            level = round(float(np.sqrt(np.mean(pcm * pcm)))) if pcm.size else 0
            print(f"麦克风音频电平 RMS={level}，播报暂停识别={paused.is_set()}", flush=True)
            next_audio_log = now + 5
        paused_input = paused.is_set()
        if paused_input and not (flow is not None and flow.can_thank()):
            active.Reset()
            continue
        if flow is not None and script_recognizer is not None:
            grammar = flow.control_grammar() if paused_input else flow.grammar()
            key = None if grammar is None else tuple(grammar)
            chosen = recognizer if grammar is None else script_recognizer
            if chosen is not active or key != previous_grammar:
                active.Reset()
                chosen.Reset()
                if grammar is not None:
                    try:
                        chosen.SetGrammar(json.dumps(grammar, ensure_ascii=False))
                    except Exception as exc:
                        print(f"限定口令切换失败：{type(exc).__name__}；保留剧本过滤，不开启自由聊天。", flush=True)
                        script_recognizer = None
                        chosen, key = recognizer, None
                        chosen.Reset()
                active, previous_grammar = chosen, key
        if active.AcceptWaveform(samples):
            text = json.loads(active.Result()).get("text", "")
            command = voice_command(text, tour=tour)
            if paused_input and command not in ("tour_next", "stop"):
                command = None
            if paused_input and command == "tour_next" and not re.search(
                    r"叮咚|丁冬|京东|今冬|dingdong|dindong", text, re.I):
                command = None  # Do not treat the speaker's own generic thanks as an interruption.
            if flow is not None:
                command = flow.route(command, text, "confirmed" if flow.phase == "dialogue" else None)
            if text:
                label = command or ("剧本外已忽略" if tour else "未匹配")
                print(f"语音识别：{text}；匹配指令：{label}", flush=True)
            if command:
                commands.put((command, text))
        elif eyes is not None:
            partial = json.loads(active.PartialResult()).get("partial", "")
            if partial:
                eyes.heard()


class BallPreview:
    def __init__(self, model_zoo, fps, distance_model=None, *, render=True):
        self.render = render
        self.tracker = create_tracker(model_zoo, fps, 15, 0.8)
        # Include the low-saturation yellow edge under bright indoor light.
        self.lower = np.array([18, 40, 50], dtype=np.uint8)
        self.upper = np.array([55, 255, 255], dtype=np.uint8)
        self.track_id = None
        self.matches = 0
        self.observation = None
        self.distance_model = distance_model
        self.last_box = None
        self.last_box_time = -float("inf")

    def update(self, frame):
        self.observation = None
        raw_detections = detect_tennis_balls(frame, self.lower, self.upper, 30, 0.55)
        now = time.monotonic()
        if now - self.last_box_time > 0.6:
            self.last_box = None
        selected = select_candidates(raw_detections, frame.shape[1], self.last_box)
        detections = np.asarray(selected, dtype=np.float32).reshape(-1, 5)
        tracker_input = detections.copy()
        # Geometry scores are not learned probabilities. An accepted, partially
        # occluded ball can otherwise fall below ByteTrack's new-track gate.
        tracker_input[:, 4] = np.maximum(tracker_input[:, 4], 0.65)
        tracks = [snapshot_track(track) for track in
                  self.tracker.update(tracker_input, frame.shape[:2], frame.shape[:2])]
        if self.render:
            for x1, y1, x2, y2, score in raw_detections:
                x1, y1, x2, y2 = map(round, (x1, y1, x2, y2))
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 180, 255), 2)
                cv2.putText(frame, f"candidate {score:.2f}", (x1, max(16, y1 - 22)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 180, 255), 1)
            draw_tracks(frame, tracks)
        summary = f"原始候选 {len(raw_detections)} 个，位置筛选后 {len(detections)} 个，轨迹 {len(tracks)} 个"
        if len(detections) != 1:
            self.track_id, self.matches = None, 0
            return summary + " · 请将网球放到画面中央，完整显示轮廓"
        # A retained tracker ID alone is insufficient: this frame must detect it.
        dx1, dy1, dx2, dy2 = detections[0, :4]
        matched = []
        for track in tracks:
            x1, y1, x2, y2 = track["bbox_xyxy"]
            intersection = max(0, min(x2, dx2) - max(x1, dx1)) * max(0, min(y2, dy2) - max(y1, dy1))
            union = (x2 - x1) * (y2 - y1) + (dx2 - dx1) * (dy2 - dy1) - intersection
            if union > 0 and intersection / union >= 0.3:
                matched.append(track)
        if len(matched) != 1:
            self.track_id, self.matches = None, 0
            return summary + " · 尚未匹配到唯一轨迹，停车"
        track = matched[0]
        track_id = track["track_id"]
        self.matches = self.matches + 1 if track_id == self.track_id else 1
        self.track_id = track_id
        x1, y1, x2, y2 = track["bbox_xyxy"]
        width = frame.shape[1]
        # Use this frame's detected outline, not a retained tracker prediction.
        diameter = max(float(dx2 - dx1), float(dy2 - dy1))
        size = diameter / width
        self.last_box = tuple(map(float, detections[0, :4]))
        self.last_box_time = now
        minimum = self.distance_model.min_diameter_px if self.distance_model else 0
        if self.matches >= 4 and diameter >= minimum:
            error = (track["center_xy"][0] - width / 2) / (width / 2)
            self.observation = (error, size)
        if self.distance_model is not None:
            distance = self.distance_model.estimate(size)
            detail = f"约 {distance / 1000:.2f} 米" if distance is not None else "尚未标定"
            if diameter < minimum:
                detail = "目标像素过少，停车"
            return (f"{summary} · 连续确认 {min(self.matches, 4)}/4 · "
                    f"直径 {diameter:.1f}px / 画面宽 {width}px · 比值 {size:.5f} · {detail}")
        centered = abs(track["center_xy"][0] - width / 2) <= width * 0.15
        if self.matches < 4 or not centered or size >= 0.12:
            return f"{summary} · 连续确认 {min(self.matches, 4)}/4 · 球大小 {size:.3f} · 模拟轮速 0"
        speed = round(60 * min(1, (0.12 - size) / 0.07))
        return f"轨迹 #{track_id} · 模拟前进 {speed} mm/s"


def show_result(frame, animal, confidence, crop_fraction=1.0):
    _, x, y, side = animal_square(frame, crop_fraction)
    cv2.rectangle(frame, (x, y), (x + side - 1, y + side - 1), (20, 220, 70), 2)
    label = display_label(animal, confidence)
    cv2.putText(frame, label, (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (20, 220, 70), 2)


def speak_reply(preview, speaker, paused, text, source="", recording=None, expression=None):
    paused.set()
    if preview.eyes is not None:
        if expression:
            preview.eyes.activity(expression)
        else:
            preview.eyes.speaking(text, error=not source)
    speaker.announce(text, recording)
    status = "正在回答" if not speaker.failed else "音频不可用，见下方文字"
    preview.set_state(status, text, source)
    print(f"回答内容：{text}；资料来源：{source or '状态提示'}", flush=True)


def camera_session(args, preview, commands, stopped, paused, speaker, knowledge, executor, lights=None, motion=None):
    remote_demo = getattr(args, "remote_demo", False)
    tour = (getattr(args, "tour_flow", None) or TourFlow()) if getattr(args, "tour", False) else None
    tour_plan = None
    if tour is not None:
        cv2.setNumThreads(1)
    render_preview = getattr(args, "preview", False)
    live_classification = remote_demo and (render_preview or tour is not None)
    performance = LoopPerformance() if getattr(args, "perf_log", False) else None
    classifier = Classifier(args.model_dir, crop_fraction=args.animal_crop)
    camera = cv2.VideoCapture(args.camera, cv2.CAP_V4L2)
    candidate = animal = None
    confidence = deadline = next_check = next_preview = resume_at = 0.0
    matches = 0
    recognition_samples = 0
    recognition_started = 0.0
    ball = None
    last_subject = None
    online_answer = None
    correct_until = 0.0
    stationary = "手柄遥控" if remote_demo else ("轮速 0" if motion is not None else "模拟轮速 0")
    next_tracking_log = 0.0
    calibration_samples = []
    speech_gate = DanceSpeechGate()
    vision_status = "连续分类已启动，等待首个结果" if live_classification else "等待识图口令"
    try:
        if not camera.isOpened():
            raise RuntimeError(f"Cannot open camera {args.camera}")
        camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if motion is not None:
            motion.start(require_start=False)
        print(f"分类模型已加载，目录 {args.model_dir}；" +
              ("分类尚未开启，等待问好和出发台词播放完成。" if tour is not None else
               "遥控预览连续分类已启动，每半秒检查一次，跳舞时暂停。" if live_classification
               else "等待识图口令后执行分类。"), flush=True)
        if tour is not None:
            print("旅行流程已就绪，先说叮咚你好，再说我们今天逛逛上海吧。出发台词播完后开启分类。", flush=True)
        fps = camera.get(cv2.CAP_PROP_FPS)
        if not np.isfinite(fps) or fps <= 0:
            fps = 30.0
        while not stopped.is_set():
            frame_time = time.monotonic()
            ok, frame = camera.read()
            if not ok:
                raise RuntimeError(f"Cannot read camera {args.camera}")
            now = time.monotonic()
            if preview.eyes is not None and not paused.is_set():
                preview.eyes.activity(motion.expression_event(now) if motion is not None else "idle")
            if motion is not None:
                motion.heartbeat(frame_time, control_time=now)
            if tour is not None and tour.watch_dance and motion is not None:
                farewell = tour.dance_finished(motion.dance_outcome())
                if farewell:
                    speech_gate.pending = None
                    speak_reply(preview, speaker, paused, farewell, expression="recognized")
                    resume_at = now + 0.6
            try:
                command, question = commands.get_nowait()
            except Empty:
                command, question = None, ""
            if command:
                print(f"处理指令：{command}，原文：{question}", flush=True)
            if tour is not None:
                accepted = tour.route(command, question, last_subject)
                if command and not accepted:
                    print(f"剧本阶段 {tour.phase}，忽略无关或不完整语音：{question}；不调用大模型。", flush=True)
                command = accepted
            command, question = speech_gate.route(command, question,
                dancing=motion is not None and motion.is_dancing(),
                ready=not paused.is_set() and online_answer is None and not deadline)
            if command == "stop":
                if tour is not None:
                    tour.cancel()
                if motion is not None:
                    motion.halt()
                ball, deadline = None, 0.0
                correct_until = 0.0
                preview.set_state("已取消舞蹈，移动由手柄控制" if remote_demo else "已停止跟球 · " + stationary)
                if preview.eyes is not None:
                    preview.eyes.activity("stopped")
            elif tour is not None and command in ("greeting", "tour_start", "tour_next", "animal", "dance") and (not paused.is_set() or command == "tour_next"):
                if command == "tour_next":
                    if online_answer is not None:
                        online_answer.cancel()
                        online_answer = None
                    speaker.interrupt()
                    last_subject = candidate = animal = None
                    matches = 0
                    knowledge.reset()
                    correct_until = 0.0
                if command == "dance":
                    try:
                        if motion is None or args.dance_config is None:
                            raise ValueError("没有配置舞蹈和 H60")
                        tour_plan = Dance.load(args.dance_config)
                    except (ValueError, TypeError, KeyError, OSError) as exc:
                        preview.set_state(f"舞蹈未启动：{exc}")
                        print(f"舞蹈未启动：{exc}", flush=True)
                        continue
                if command in ("animal", "tour_start", "tour_next") and motion is not None:
                    motion.halt()
                    tour.watch_dance = False
                if command in ("tour_start", "tour_next", "animal"):
                    deadline = 0.0
                phrase = tour.cue(command)
                speak_reply(preview, speaker, paused, phrase, expression="thinking" if command == "animal" else "speaking")
                resume_at = now + 0.6
            elif command == "dance" and not paused.is_set():
                if motion is None or args.dance_config is None:
                    preview.set_state("请配置 H60 串口和舞蹈配置文件")
                else:
                    # request_dance atomically replaces follow, and ignores an
                    # already running dance. Invalid tuning must still halt.
                    ball, deadline, last_subject = None, 0.0, None
                    try:
                        if not motion.request_dance(Dance.load(args.dance_config)):
                            preview.set_state(motion.describe())
                            print("跳舞请求未执行：" + motion.describe(), flush=True)
                    except (ValueError, TypeError, KeyError, OSError) as exc:
                        motion.halt(reason="舞蹈参数无效")
                        preview.set_state(f"舞蹈参数错误，已停车：{exc}")
                        print(f"舞蹈参数错误：{exc}", flush=True)
            elif command == "animal" and not paused.is_set():
                if motion is not None:
                    motion.halt()
                ball = None
                last_subject = None
                knowledge.reset()
                correct_until = 0.0
                paused.set()
                deadline, next_check = now + 4.5, now
                recognition_samples = 0
                recognition_started = now
                if preview.eyes is not None:
                    preview.eyes.activity("recognizing")
                candidate, matches = None, 0
                preview.set_state(stationary + " · 正在识图…")
            elif command == "knowledge" and not paused.is_set():
                if motion is not None:
                    motion.halt()
                ball = None
                if tour is not None and tour.enabled:
                    tour.phase = "dialogue"
                paused.set()
                preview.set_state("正在请大模型回答…")
                if preview.eyes is not None:
                    preview.eyes.activity("thinking")
                print(f"对话主题：{last_subject or '自由问答'}；问题：{question}", flush=True)
                online_answer = executor.submit(knowledge.answer, last_subject, question,
                    diagnostic=lambda message: print(f"问答诊断：{message}", flush=True))
            elif command == "follow" and not paused.is_set():
                if remote_demo:
                    message = "遥控演示模式已禁用跟随，请用手柄移动，识图和问答随时可用"
                    preview.set_state(message)
                    print(message, flush=True)
                elif args.model_zoo is None:
                    preview.set_state("当前未启用网球调试")
                else:
                    last_subject = None
                    correct_until = 0.0
                    if motion is None or motion.request_follow():
                        ball = BallPreview(args.model_zoo, fps, args.ball_distance_model, render=render_preview)
                        print("已进入网球跟随：请将单个网球放入镜头。", flush=True)
                    else:
                        preview.set_state(motion.describe())
            if ball is not None:
                if lights is not None:
                    lights.publish("tracking", now)
                status = ball.update(frame)
                if args.calibrate_distance_mm:
                    if ball.observation is not None and abs(ball.observation[0]) < 0.2:
                        calibration_samples.append(ball.observation[1])
                        calibration_samples = calibration_samples[-30:]
                    if len(calibration_samples) == 30:
                        size = float(np.median(calibration_samples))
                        if max(calibration_samples) - min(calibration_samples) <= size * 0.1:
                            args.ball_distance_model.save_reference(args.distance_config, args.calibrate_distance_mm, size)
                            print(f"距离标定已保存：{args.distance_config}，参考距离 {args.calibrate_distance_mm}mm，参考比值 {size:.5f}", flush=True)
                            stopped.set()
                    status += f" · 标定采样 {len(calibration_samples)}/30，请保持球在已量好的位置"
                if motion is not None:
                    motion.observe(ball.observation, frame_time)
                    status = status + " · " + motion.describe()
                if preview.eyes is not None:
                    preview.eyes.activity(motion.expression_event(now) if motion is not None else
                                          ("follow" if ball.observation is not None else "searching"))
                if now >= next_tracking_log:
                    print(f"跟随状态：{status}；网球位置：{ball.observation}", flush=True)
                    next_tracking_log = now + 1
                if render_preview and now >= next_preview:
                    preview.set_state("网球追踪 · " + status)
                    preview.update_frame(frame)
                    next_preview = now + 0.15
                if performance is not None:
                    performance.record(frame_time, now, time.monotonic())
                continue
            # Live classification is for the remote preview only. Never run
            # idle inference during a dance or while answering a question.
            live_ready = (live_classification and not deadline and not paused.is_set()
                          and (tour is None or tour.enabled)
                          and online_answer is None
                          and not (motion is not None and motion.is_dancing()))
            if (deadline or live_ready) and now >= next_check:
                inference_started = time.monotonic()
                animal, confidence = classifier.recognize(frame, args.animal_threshold)
                inference_ms = (time.monotonic() - inference_started) * 1000
                print(f"识图结果：{animal or '未通过'}，分数 {confidence}；{classifier.diagnostic}", flush=True)
                next_check = time.monotonic() + (0.35 if deadline else 0.5)
                matches = matches + 1 if animal == candidate else 1
                candidate = animal
                required = confirmation_count(candidate)
                if deadline:
                    recognition_samples += 1
                    confirmed = min(matches, required) if candidate else 0
                    progress = (f"{stationary} · 正在识图，连续确认 {confirmed}/{required}，本轮采样 {recognition_samples} 次，"
                                f"单次分类 {inference_ms:.0f}ms")
                    preview.set_state(progress, preview.state[1], preview.source)
                    print(progress, flush=True)
                if live_ready:
                    score = f"，分数 {confidence:.1%}" if confidence is not None else ""
                    vision_status = (f"连续分类 {animal or '未通过'}{score}，确认 {min(matches, required)}/{required}"
                                     f" · {classifier.diagnostic}")
                    if matches >= required and last_subject != candidate and (tour is None or tour.phase == "travelling"):
                        last_subject = candidate
                        knowledge.reset(last_subject)
                        if candidate:
                            correct_until = time.monotonic() + 2.5
                        print(f"连续识图主题更新：{last_subject or '未识别'}", flush=True)
            decision_time = time.monotonic()
            required = confirmation_count(candidate)
            if deadline and ((candidate and matches >= required) or decision_time >= deadline or
                             (tour is not None and recognition_samples >= 10)):
                answer = candidate if matches >= required else None
                print(f"识图确认结束：{answer or '未完成连续确认'}，连续 {min(matches, required) if candidate else 0}/{required}，"
                      f"本轮采样 {recognition_samples} 次，总耗时 {decision_time - recognition_started:.2f}s", flush=True)
                last_subject = answer
                knowledge.reset(answer)
                correct_until = time.monotonic() + 2.5 if answer else 0.0
                if tour is not None:
                    tour.recognized(success=bool(answer))
                phrase = SUBJECTS[answer] if answer else UNKNOWN
                recording = recording_for(args, answer or "unknown")
                speak_reply(preview, speaker, paused, phrase, recording=recording,
                            expression="recognized" if answer else "error")
                deadline, resume_at = 0.0, now + 0.6
            if online_answer is not None and online_answer.done():
                try:
                    text, source = online_answer.result()
                except Exception as exc:
                    print(f"问答任务失败：{type(exc).__name__}", flush=True)
                    text, source = UNAVAILABLE, ""
                correct_until = time.monotonic() + 2.5 if source else 0.0
                online_answer = None
                speak_reply(preview, speaker, paused, text, source)
                resume_at = now + 0.6
            if paused.is_set() and not deadline and online_answer is None:
                if speaker.busy.locked():
                    resume_at = now + 0.6
                elif now >= resume_at:
                    paused.clear()
                    if preview.eyes is not None:
                        preview.eyes.activity("error" if speaker.failed else "idle")
                    preview.set_state("等待下一条语音指令 · " + stationary, preview.state[1])
                    if tour is not None and tour.pending is not None:
                        action = tour.speech_finished(failed=speaker.failed)
                        if action in ("begin", "next", "recognize"):
                            last_subject = candidate = animal = None
                            matches = 0
                            knowledge.reset()
                            next_check = now
                            correct_until = 0.0
                        if action == "recognize":
                            # Field inference completed only three samples in
                            # 4.5 s. Allow subject-specific confirmation on X5
                            # inference to finish, with bounded time/samples.
                            deadline = time.monotonic() + 20.0
                            recognition_started = time.monotonic()
                            recognition_samples = 0
                            paused.set()
                            preview.set_state("正在识图，等待连续确认", preview.state[1], preview.source)
                            if preview.eyes is not None:
                                preview.eyes.activity("recognizing")
                        elif action == "dance":
                            if not motion.request_dance(tour_plan):
                                tour.cancel()
                                print("舞蹈未启动：" + motion.describe(), flush=True)
                        elif action is None and speaker.failed:
                            print("固定台词播放失败，未执行后续识图或舞蹈，请检查音频后重试。", flush=True)
            if render_preview and now >= next_preview:
                show_result(frame, animal, confidence, args.animal_crop)
                if motion is not None and not paused.is_set():
                    status = motion.describe()
                    if live_classification and not motion.is_dancing():
                        visual = "正在识图，等待连续确认" if deadline else vision_status
                        if tour is not None and not tour.enabled:
                            visual = "等待开始旅行，分类尚未开启"
                        status = visual + " · " + status
                    if tour is not None:
                        status = tour.stage_hint() + " · " + status
                    preview.set_state(status, preview.state[1], preview.source)
                preview.update_frame(frame)
                next_preview = now + 0.15
            light_now = time.monotonic()
            light_state = (tour.light_state(light_now, correct_until) if tour is not None else
                           "correct" if light_now < correct_until else "idle")
            if lights is not None:
                lights.publish(light_state, light_now)
            if motion is not None and getattr(args, "h60_rgb", False):
                motion.set_light(COLOURS[light_state])
            if performance is not None:
                performance.record(frame_time, now, time.monotonic())
        if not args.calibrate_distance_mm:
            raise RuntimeError("Microphone capture ended")
    finally:
        if motion is not None:
            motion.close()
        camera.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=Path("model"))
    parser.add_argument("--asr-model", type=Path, default=Path("vosk-model-small-cn-0.22"))
    parser.add_argument("--knowledge-dir", type=Path, default=Path("knowledge"))
    parser.add_argument("--deepseek-key-file", type=Path, default=DEFAULT_KEY)
    parser.add_argument("--deepseek-model", default=os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"))
    parser.add_argument("--model-zoo", type=Path, help="Enable tennis tracking; add --h60-port for real motion")
    parser.add_argument("--camera", default="/dev/video0")
    parser.add_argument("--animal-crop", type=float, default=0.65,
                        help="Central square side as a fraction of image short side, 0.25..1")
    parser.add_argument("--animal-threshold", type=float, default=0.65,
                        help="Minimum animal confidence, 0.1..1")
    parser.add_argument("--mic", default="plughw:CARD=Device_1,DEV=0")
    parser.add_argument("--audio-device", default="plughw:CARD=Device,DEV=0")
    parser.add_argument("--tts-engine", choices=("deepseek", "espeak"), default=os.environ.get("DINGDONG_TTS_ENGINE", "deepseek"))
    parser.add_argument("--tts-voice", choices=("stella", "tide"), default=os.environ.get("DINGDONG_TTS_VOICE", "tide"))
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--preview", dest="preview", action="store_true",
                        help="Enable the loopback web preview for debugging")
    parser.add_argument("--no-preview", dest="preview", action="store_false",
                        help="Disable web preview, JPEG encoding and annotations (default)")
    parser.set_defaults(preview=False)
    parser.add_argument("--perf-log", action="store_true", help="Log camera-loop speed and average timings every 5 seconds")
    parser.add_argument("--h60-port", help="Connect H60 directly, e.g. /dev/ttyACM0; voice starts motion")
    parser.add_argument("--follow-config", type=Path, help="JSON file with gentle follow parameters")
    parser.add_argument("--dance-config", type=Path, help="JSON choreography, reloaded for each voice request")
    parser.add_argument("--start-follow", action="store_true",
                        help="Start ball following immediately after startup, for camera/motion testing")
    parser.add_argument("--remote-demo", action="store_true",
                        help="Keep gamepad driving independent of vision and dialogue; voice dance temporarily acquires H60; disable following")
    parser.add_argument("--tour", action="store_true", help="Enable the fixed Shanghai tour dialogue flow")
    parser.add_argument("--h60-rgb", action="store_true", help="Send RGB to the independent H60 remote WS2812 firmware")
    parser.add_argument("--distance-config", type=Path, help="One-point ball distance calibration and follow range")
    parser.add_argument("--calibrate-distance-mm", type=float, default=0,
                        help="Measure ball size at this known lens-to-ball distance, without motor control")
    parser.add_argument("--rgb-state", default=os.environ.get("DINGDONG_RGB_STATE"),
                        help="Optional state file shared with the H60 bridge")
    parser.add_argument("--eye-config", type=Path, help="ESP32 LAN eye URLs and scene mapping JSON")
    args = parser.parse_args()
    if args.tour and not args.remote_demo:
        parser.error("--tour requires --remote-demo")
    if not 0.25 <= args.animal_crop <= 1 or not 0.1 <= args.animal_threshold <= 1:
        parser.error("--animal-crop must be 0.25..1 and --animal-threshold must be 0.1..1")
    if args.remote_demo and (args.start_follow or args.calibrate_distance_mm):
        parser.error("--remote-demo cannot be combined with following or distance calibration")
    if args.remote_demo and not args.h60_port:
        parser.error("--remote-demo requires --h60-port")
    follow_config = FollowConfig() if args.remote_demo else FollowConfig.load(args.follow_config)
    if args.h60_port and args.model_zoo is None and not args.remote_demo:
        parser.error("--h60-port requires --model-zoo")
    if args.start_follow and args.model_zoo is None:
        parser.error("--start-follow requires --model-zoo")
    if args.calibrate_distance_mm and (not args.distance_config or args.model_zoo is None
            or not 200 <= args.calibrate_distance_mm <= 5000):
        parser.error("Calibration needs --distance-config, --model-zoo and a reference distance of 200..5000 mm")
    args.ball_distance_model = (BallDistance.load(args.distance_config)
                                if args.distance_config and not args.remote_demo else None)
    knowledge = Knowledge(args.knowledge_dir, load_key(args.deepseek_key_file), args.deepseek_model)
    from vosk import KaldiRecognizer, Model, SetLogLevel

    SetLogLevel(-1)
    asr_model = Model(str(args.asr_model))
    recognizer = KaldiRecognizer(asr_model, 16000)
    args.tour_flow = TourFlow() if args.tour else None
    script_recognizer = None
    if args.tour:
        try:
            script_recognizer = KaldiRecognizer(asr_model, 16000,
                                               json.dumps(args.tour_flow.grammar(), ensure_ascii=False))
        except Exception as exc:
            print(f"限定口令识别器暂不可用：{type(exc).__name__}；继续使用剧本阶段过滤，关闭自由聊天。", flush=True)
    try:
        eyes = Expressions(load_eye_config(args.eye_config))
    except (ValueError, TypeError, OSError) as exc:
        parser.error(f"Invalid eye configuration: {exc}")
    preview = Preview(eyes, enabled=args.preview)
    server = None
    commands, stopped, paused = SimpleQueue(), Event(), Event()
    if args.start_follow or args.calibrate_distance_mm:
        commands.put(("follow", "启动跟随测试"))
    speaker_options = dict(engine=args.tts_engine, voice=args.tts_voice, key_file=args.deepseek_key_file)
    speaker = (TourCommentary(args.audio_device, print, cache_dir=Path.home() / ".cache/dingdong/tour-voice",
                              **speaker_options) if args.tour else
               Commentary(args.audio_device, print, **speaker_options))
    lights = LightState(args.rgb_state) if args.rgb_state else None
    motion = (FollowMotion(args.h60_port, follow_config, distance_model=args.ball_distance_model,
                           remote_demo=args.remote_demo, enable_rgb=args.h60_rgb)
              if args.h60_port and not args.calibrate_distance_mm else None)
    recorder = None
    try:
        server = start_preview(preview, args.port, tracking=args.model_zoo is not None and not args.remote_demo,
                               continuous=args.remote_demo and args.preview, tour=args.tour)
        print(f"录音设备：{args.mic}；摄像头：{args.camera}", flush=True)
        if args.calibrate_distance_mm:
            print(f"距离标定：将球放在镜头前 {args.calibrate_distance_mm}mm 的实测位置，保持画面中央、同一高度。", flush=True)
        recorder = subprocess.Popen(
            ["arecord", "-q", "-D", args.mic, "-c", "1", "-r", "16000", "-f", "S16_LE", "-t", "raw"],
            stdout=subprocess.PIPE,
        )
        eyes.start()
        Thread(target=listen, args=(recorder, recognizer, commands, stopped, paused, eyes, args.tour,
                                   args.tour_flow, script_recognizer), daemon=True).start()
        print("剧本模式已开启，等待叮咚你好；成功识图后才开放本站知识问答。" if args.tour else
              "开放语音对话已开启，可以直接提问。", flush=True)
        with ThreadPoolExecutor(max_workers=1) as executor:
            camera_session(args, preview, commands, stopped, paused, speaker, knowledge, executor, lights, motion)
    except KeyboardInterrupt:
        pass
    except Exception:
        eyes.activity("error")
        raise
    finally:
        stopped.set()
        eyes.close()
        if recorder is not None:
            recorder.terminate()
            recorder.wait()
        if server is not None:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
