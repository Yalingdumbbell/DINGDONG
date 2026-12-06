"""Non-blocking LAN expression control. No dialogue or audio is sent to the eyes."""
import argparse
import json
from pathlib import Path
from threading import Event, Lock, Thread
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4
from .eye_sync import Coordinator


EMOTIONS = ("calm", "joy", "curiosity", "sadness", "sleepy", "alert")
DEFAULT_EVENTS = {
    "idle": "calm", "listening": "curiosity", "thinking": "curiosity",
    "recognizing": "curiosity", "speaking": "calm", "recognized": "joy",
    "follow": "alert", "searching": "curiosity", "dance": "joy",
    "stopped": "calm", "error": "sadness", "sleepy": "sleepy",
}


def answer_emotion(text):
    # Choose from the final spoken answer, without another cloud request.
    for emotion, words in (
        ("sadness", ("难过", "伤心", "对不起", "灭绝", "受伤", "别担心", "没看清", "无法连接", "没有收到完整")),
        ("alert", ("小心", "危险", "注意安全")),
        ("sleepy", ("晚安", "早点休息", "好梦")),
        ("joy", ("开心", "可爱", "喜欢", "欢迎", "谢谢", "好棒", "真棒", "哈哈", "有趣", "高兴")),
    ):
        if any(word in text for word in words):
            return emotion
    return "calm"


def load_config(path):
    if path is None or not Path(path).exists():
        return {"devices": [], "events": dict(DEFAULT_EVENTS)}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("eye configuration must be a JSON object")
    devices = data.get("devices", [])
    if not isinstance(devices, list) or len(devices) > 4:
        raise ValueError("eye devices must be a list of at most four URLs")
    clean = []
    for value in devices:
        if not isinstance(value, str):
            raise ValueError("each eye device must be an http:// address")
        url = urlsplit(value)
        if (url.scheme != "http" or not url.hostname or url.username or url.password
                or url.path not in ("", "/") or url.query or url.fragment):
            raise ValueError("eye device URL must be http://hostname[:port] without a path")
        _ = url.port  # Validate the optional numeric port.
        clean.append(value.rstrip("/"))
    events = dict(DEFAULT_EVENTS)
    overrides = data.get("events", {})
    if not isinstance(overrides, dict) or any(k not in events or v not in EMOTIONS for k, v in overrides.items()):
        raise ValueError("eye events must map known scene names to supported emotions")
    events.update(overrides)
    return {"devices": list(dict.fromkeys(clean)), "events": events}


def exchange(url, emotion, command_id):
    # Ignore HTTP_PROXY on this local connection. Reply confirms actual playback.
    body = urlencode(dict(emotion=emotion, id=command_id, ttl_ms=6000)).encode("ascii")
    request = Request(url + "/api/expression", data=body,
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
    with build_opener(ProxyHandler({})).open(request, timeout=0.8) as response:
        reply = json.loads(response.read(4096))
    if (reply.get("ok") is not True or reply.get("id") != command_id
            or reply.get("emotion") != emotion or reply.get("playing") is not True):
        raise ValueError("eye did not confirm requested GIF playback")
    return reply


class Expressions:
    def __init__(self, config=None, log=print):
        config = config or {"devices": [], "events": dict(DEFAULT_EVENTS)}
        self.devices, self.events = config["devices"], config["events"]
        self.log = log
        self.lock = Lock()
        self.stopped = Event()
        self.wake = Event()
        self.scene = "idle"
        self.response = None
        self.listening_until = 0.0
        self.error_until = 0.0
        self.session = uuid4().hex[:12]
        self.thread = None
        self.health = {}

    def activity(self, scene):
        if scene not in self.events:
            raise ValueError("unknown expression scene")
        with self.lock:
            now = time.monotonic()
            if scene == "idle" and self.scene == "error" and now < self.error_until:
                return
            self.error_until = now + 2.0 if scene == "error" else 0.0
            if self.scene == scene:
                return
            self.scene = scene
            self.response = None
            self.listening_until = 0.0
        self.wake.set()

    def heard(self):
        changed = False
        with self.lock:
            if self.scene in ("idle", "follow", "searching"):
                changed = time.monotonic() >= self.listening_until
                self.listening_until = time.monotonic() + 1.2
        if changed:
            self.wake.set()

    def speaking(self, text, error=False):
        with self.lock:
            self.scene = "speaking"
            emotion = answer_emotion(text)
            self.response = self.events["error"] if error else (
                self.events["speaking"] if emotion == "calm" else emotion)
            self.listening_until = 0.0
        self.wake.set()

    def current(self):
        with self.lock:
            if time.monotonic() < self.listening_until:
                return "listening", self.events["listening"]
            return self.scene, self.response or self.events[self.scene]

    def snapshot(self):
        with self.lock:
            return {key: dict(value) for key, value in self.health.items()}

    def start(self):
        if not self.devices:
            self.log("眼睛尚未配置，在 eye_config.json 填写 ESP32 地址后可启用。")
        if self.devices and self.thread is None:
            self.thread = Thread(target=self._run, name="esp32-eyes", daemon=True)
            self.thread.start()

    def _run(self):
        previous = None
        coordinator = Coordinator(self.devices, self.session, self.log)
        try:
            while not self.stopped.is_set():
                self.wake.clear()
                scene, emotion = self.current()
                if emotion != previous:
                    previous = emotion
                    self.log(f"眼睛场景 {scene}，表情 {emotion}")
                try:
                    states = coordinator.tick(emotion, lambda: self.current()[1] == emotion)
                except Exception as exc:
                    states = {url: dict(online=False, synchronized=False, error=str(exc)[:180]) for url in self.devices}
                for url, health in states.items():
                    with self.lock:
                        old = self.health.get(url, {})
                        self.health[url] = health
                    keys = ("online", "synchronized", "scheduled")
                    if tuple(old.get(k) for k in keys) != tuple(health.get(k) for k in keys):
                        if health["online"]:
                            detail = ("已确认共同计划，等待定时启动" if health.get("scheduled") else
                                      "已同步，正在播放") if health.get("synchronized") else "已连接，等待双眼准备"
                        else:
                            detail = "同步未就绪，正在重试 " + health["error"]
                        self.log(f"眼睛 {url} {detail}")
                # Heartbeats contain no playback command; epoch remains immutable.
                self.wake.wait(1.0)
        finally:
            coordinator.close()

    def close(self):
        self.stopped.set()
        self.wake.set()
        if self.thread is not None:
            self.thread.join(timeout=2)


def main():
    parser = argparse.ArgumentParser(description="Test ESP32 eyes without opening H60 or camera")
    parser.add_argument("--url", required=True, help="e.g. http://192.168.1.30")
    parser.add_argument("--emotion", choices=EMOTIONS, default="joy")
    args = parser.parse_args()
    try:
        config = {"devices": [args.url]}
        # Apply the same URL validation as the application.
        url = urlsplit(args.url)
        if url.scheme != "http" or not url.hostname or url.path not in ("", "/") or url.query or url.fragment or url.username:
            raise ValueError("Use http://ESP32_IP without an extra path")
        print(json.dumps(exchange(config["devices"][0].rstrip("/"), args.emotion, uuid4().hex), ensure_ascii=False))
    except Exception as exc:
        parser.exit(1, f"眼睛测试失败 {type(exc).__name__}，请检查 Wi-Fi、IP 和表情素材。\n")


if __name__ == "__main__":
    main()
