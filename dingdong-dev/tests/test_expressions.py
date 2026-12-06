import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs

from dingdong.expressions import Expressions, DEFAULT_EVENTS, answer_emotion, exchange, load_config


class ExpressionsTests(unittest.TestCase):
    def test_scene_and_answer_emotion(self):
        eyes = Expressions()
        self.assertEqual(eyes.current(), ("idle", "calm"))
        eyes.activity("dance")
        self.assertEqual(eyes.current()[1], "joy")
        eyes.activity("searching")
        self.assertEqual(eyes.current()[1], "curiosity")
        eyes.speaking("小熊猫很可爱，喜欢吃竹子")
        self.assertEqual(eyes.current()[1], "joy")
        eyes.speaking("别担心，我陪着你")
        self.assertEqual(eyes.current()[1], "sadness")
        eyes.activity("idle")
        self.assertEqual(eyes.current(), ("idle", "calm"))
        self.assertEqual(answer_emotion("晚安，祝你好梦"), "sleepy")
        self.assertEqual(answer_emotion("请小心，注意安全"), "alert")

    def test_listening_expires_and_cannot_override_thinking_or_answer(self):
        eyes = Expressions()
        with patch("dingdong.expressions.time.monotonic", return_value=1):
            eyes.heard()
            self.assertEqual(eyes.current()[0], "listening")
        with patch("dingdong.expressions.time.monotonic", return_value=3):
            self.assertEqual(eyes.current()[0], "idle")
            eyes.activity("thinking")
            eyes.heard()
            self.assertEqual(eyes.current()[0], "thinking")
            eyes.speaking("你好")
            eyes.heard()
            self.assertEqual(eyes.current()[0], "speaking")

    def test_config_preserves_defaults_and_rejects_bad_targets(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "eyes.json"
            self.assertEqual(load_config(path)["devices"], [])
            for devices in (["https://eye"], ["http://user:pass@eye"], ["http://eye/upload"], "http://eye"):
                path.write_text(json.dumps({"devices": devices}))
                with self.assertRaises(ValueError):
                    load_config(path)
            path.write_text(json.dumps({"devices": ["http://eye", "http://eye/"], "events": {"dance": "alert"}}))
            config = load_config(path)
            self.assertEqual(config["devices"], ["http://eye"])
            self.assertEqual(config["events"]["dance"], "alert")
            self.assertEqual(config["events"]["thinking"], "curiosity")

    def test_error_is_visible_before_idle_and_new_question_can_override_it(self):
        eyes = Expressions()
        with patch("dingdong.expressions.time.monotonic", return_value=0):
            eyes.activity("error")
        with patch("dingdong.expressions.time.monotonic", return_value=1):
            eyes.activity("idle")
            self.assertEqual(eyes.current()[0], "error")
            eyes.activity("thinking")
            self.assertEqual(eyes.current()[0], "thinking")
            eyes.activity("error")
        with patch("dingdong.expressions.time.monotonic", return_value=4):
            eyes.activity("idle")
            self.assertEqual(eyes.current()[0], "idle")

    def test_offline_display_does_not_block_scene_changes_and_can_recover(self):
        eyes = Expressions({"devices": ["http://fake-eye"], "events": dict(DEFAULT_EVENTS)}, log=lambda _: None)
        calls = []
        class FakeCoordinator:
            def __init__(self, *_): pass
            def tick(self, emotion, still_current):
                calls.append((emotion, "same-schedule"))
                return {"http://fake-eye": dict(online=len(calls) > 1, playing=True,
                    synchronized=True, emotion=emotion, error="offline")}
            def close(self): pass
        with patch("dingdong.expressions.Coordinator", FakeCoordinator):
            eyes.start()
            try:
                deadline = time.monotonic() + 2
                while not calls and time.monotonic() < deadline:
                    time.sleep(.01)
                eyes.activity("dance")
                while not eyes.snapshot().get("http://fake-eye", {}).get("online") and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertTrue(eyes.snapshot()["http://fake-eye"]["online"])
                self.assertEqual(calls[-1][0], "joy")
            finally:
                eyes.close()

    def test_real_http_exchange_and_ack_validation(self):
        class Handler(BaseHTTPRequestHandler):
            playing = True
            def do_POST(self):
                data = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
                self.server.received = self.path, data
                body = json.dumps(dict(ok=True, emotion=data["emotion"][0], id=data["id"][0],
                                       playing=self.playing, role="left")).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *_):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            reply = exchange(url, "joy", "session-1")
            self.assertEqual(reply["role"], "left")
            self.assertEqual(server.received[0], "/api/expression")
            self.assertEqual(server.received[1]["ttl_ms"], ["6000"])
            Handler.playing = False
            with self.assertRaises(ValueError):
                exchange(url, "joy", "session-2")
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    unittest.main()
