"""Headless mode must avoid rendering while preserving perception and control."""
import importlib
import sys
from pathlib import Path
from queue import SimpleQueue
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch, call

import numpy as np

with patch.dict(sys.modules, {"cv2": Mock()}):
    dialogue = importlib.import_module("dingdong.animal_dialogue")


class HeadlessTests(unittest.TestCase):
    def test_disabled_preview_never_encodes_even_if_called(self):
        eyes = Mock()
        preview = dialogue.Preview(eyes, enabled=False)
        preview.set_state("正在回答", "你好")
        with patch.object(dialogue.cv2, "imencode") as encode:
            preview.update_frame(np.zeros((480, 640, 3), dtype=np.uint8))
        encode.assert_not_called()
        self.assertEqual(preview.frame, b"")
        self.assertEqual(preview.number, 0)
        self.assertEqual(preview.state, ("正在回答", "你好"))
        self.assertIs(preview.eyes, eyes)

    def test_enabled_preview_still_encodes(self):
        preview = dialogue.Preview(enabled=True)
        with patch.object(dialogue.cv2, "imencode", return_value=(True, np.array([1, 2], dtype=np.uint8))):
            preview.update_frame(np.zeros((2, 2, 3), dtype=np.uint8))
        self.assertEqual(preview.frame, b"\x01\x02")
        self.assertEqual(preview.number, 1)

    def test_disabled_preview_does_not_bind_port_or_start_thread(self):
        with patch.object(dialogue, "ThreadingHTTPServer") as server, \
                patch.object(dialogue, "Thread") as thread, patch("builtins.print"):
            self.assertIsNone(dialogue.start_preview(dialogue.Preview(enabled=False), 8765, tracking=True))
        server.assert_not_called()
        thread.assert_not_called()

    def test_debug_preview_can_start_explicitly(self):
        with patch.object(dialogue, "ThreadingHTTPServer") as server, \
                patch.object(dialogue, "Thread") as thread, patch("builtins.print"):
            self.assertIs(dialogue.start_preview(dialogue.Preview(enabled=True), 8765), server.return_value)
        self.assertEqual(server.call_args.args[0], ("127.0.0.1", 8765))
        thread.return_value.start.assert_called_once()

    def test_debug_preview_closes_socket_if_thread_start_fails(self):
        with patch.object(dialogue, "ThreadingHTTPServer") as server, \
                patch.object(dialogue, "Thread") as thread:
            thread.return_value.start.side_effect = RuntimeError("thread failure")
            with self.assertRaises(RuntimeError):
                dialogue.start_preview(dialogue.Preview(enabled=True), 8765)
        server.return_value.server_close.assert_called_once()

    def tracker(self, render):
        with patch.object(dialogue, "create_tracker"):
            tracker = dialogue.BallPreview(None, 30, render=render)
        tracker.tracker.update.return_value = [Mock(tlbr=(300, 200, 340, 240), track_id=1, score=0.9)]
        return tracker

    def test_headless_tracking_matches_debug_observation_without_drawing(self):
        results = []
        for render in (False, True):
            tracker = self.tracker(render)
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            with patch.object(dialogue, "detect_tennis_balls", return_value=np.array([[300, 200, 340, 240, 0.9]])), \
                    patch.object(dialogue, "draw_tracks") as draw, \
                    patch.object(dialogue.cv2, "rectangle") as rectangle, \
                    patch.object(dialogue.cv2, "putText") as text:
                for _ in range(4):
                    tracker.update(frame)
            self.assertEqual(draw.called, render)
            self.assertEqual(rectangle.called, render)
            self.assertEqual(text.called, render)
            self.assertFalse(np.any(frame))
            results.append(tracker.observation)
        self.assertEqual(results, [(0, 0.0625), (0, 0.0625)])

    def test_headless_retained_track_cannot_drive_without_current_detection(self):
        tracker = self.tracker(False)
        tracker.matches, tracker.track_id = 20, 1
        with patch.object(dialogue, "detect_tennis_balls", return_value=np.empty((0, 5))):
            tracker.update(np.zeros((480, 640, 3), dtype=np.uint8))
        self.assertIsNone(tracker.observation)

    def run_camera(self, *, render=False, command=None, motion=None, remote_demo=False):
        stopped, paused, commands = Event(), Event(), SimpleQueue()
        if command:
            commands.put((command, "测试指令"))
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        camera = Mock()
        camera.get.return_value = 30
        def read():
            stopped.set()
            return True, frame
        camera.read.side_effect = read
        args = SimpleNamespace(model_dir=Path("unused"), animal_crop=0.65, animal_threshold=0.65,
                               camera="unused", calibrate_distance_mm=0, preview=render,
                               model_zoo=Path("unused"), ball_distance_model=None, remote_demo=remote_demo)
        preview = dialogue.Preview(Mock(), enabled=render)
        ball = Mock(observation=(0, 0.06))
        ball.update.return_value = "跟随测试"
        executor = Mock()
        executor.submit.return_value.done.return_value = False
        with patch.object(dialogue, "Classifier") as classifier, \
                patch.object(dialogue.cv2, "VideoCapture", return_value=camera), \
                patch.object(dialogue.cv2, "imencode", return_value=(True, np.zeros(4, dtype=np.uint8))) as encode, \
                patch.object(dialogue, "show_result") as draw, \
                patch.object(dialogue, "BallPreview", return_value=ball) as ball_factory, patch("builtins.print"):
            classifier.return_value.recognize.return_value = (None, 0.1)
            with self.assertRaisesRegex(RuntimeError, "Microphone capture ended"):
                dialogue.camera_session(args, preview, commands, stopped, paused,
                                        Mock(), Mock(), executor, motion=motion)
        return preview, encode, draw, classifier, ball_factory

    def test_headless_idle_skips_jpeg_and_annotations(self):
        preview, encode, draw, _, _ = self.run_camera()
        encode.assert_not_called()
        draw.assert_not_called()
        self.assertEqual(preview.number, 0)

    def test_headless_image_request_still_runs_recognition_and_eye_event(self):
        preview, encode, draw, classifier, _ = self.run_camera(command="animal")
        classifier.return_value.recognize.assert_called_once()
        preview.eyes.activity.assert_any_call("recognizing")
        encode.assert_not_called()
        draw.assert_not_called()

    def test_headless_follow_keeps_heartbeat_observation_and_eye_event(self):
        motion = Mock()
        motion.is_dancing.return_value = False
        motion.expression_event.return_value = "follow"
        motion.describe.return_value = "跟随中"
        preview, encode, draw, _, factory = self.run_camera(command="follow", motion=motion)
        motion.start.assert_called_once_with(require_start=False)
        motion.heartbeat.assert_called_once()
        self.assertEqual(motion.observe.call_args.args[0], (0, 0.06))
        self.assertFalse(factory.call_args.kwargs["render"])
        preview.eyes.activity.assert_any_call("follow")
        encode.assert_not_called()
        draw.assert_not_called()

    def test_debug_camera_still_encodes_and_draws(self):
        preview, encode, draw, _, _ = self.run_camera(render=True)
        encode.assert_called_once()
        draw.assert_called_once()
        self.assertEqual(preview.number, 1)

    def test_remote_preview_starts_classifier_without_voice_command(self):
        motion = Mock()
        motion.is_dancing.return_value = False
        motion.describe.return_value = "手柄遥控"
        preview, _, _, classifier, _ = self.run_camera(render=True, remote_demo=True, motion=motion)
        classifier.return_value.recognize.assert_called_once()
        self.assertIn("连续分类", preview.state[0])
        self.assertIn("确认 1/4", preview.state[0])

    def test_remote_headless_idle_still_waits_for_command(self):
        _, _, _, classifier, _ = self.run_camera(remote_demo=True)
        classifier.return_value.recognize.assert_not_called()

    def test_remote_preview_skips_classification_during_dance(self):
        motion = Mock()
        motion.is_dancing.return_value = True
        _, _, _, classifier, _ = self.run_camera(render=True, remote_demo=True, motion=motion)
        classifier.return_value.recognize.assert_not_called()

    def test_remote_preview_confirms_and_clears_topic_before_questions(self):
        for clear in (False, True):
            with self.subTest(clear=clear):
                results = [("cat", .9)] * 8 + ([(None, .1)] * 4 if clear else [])
                stopped, paused, commands = Event(), Event(), SimpleQueue()
                knowledge, executor, speaker, motion = Mock(), Mock(), Mock(), Mock()
                executor.submit.return_value.done.return_value = False
                motion.is_dancing.return_value = False
                motion.describe.return_value = "手柄遥控"
                args = SimpleNamespace(model_dir=Path("unused"), animal_crop=.65, animal_threshold=.65,
                                       camera="unused", calibrate_distance_mm=0, preview=True, remote_demo=True)
                camera = Mock()
                camera.get.return_value = 30
                index = 0
                frame = np.zeros((480, 640, 3), dtype=np.uint8)
                with patch.object(dialogue.time, "monotonic", return_value=0) as clock, \
                        patch.object(dialogue, "Classifier") as classifier, \
                        patch.object(dialogue.cv2, "VideoCapture", return_value=camera), \
                        patch.object(dialogue, "show_result"), \
                        patch.object(dialogue.cv2, "imencode", return_value=(True, np.zeros(4, dtype=np.uint8))), \
                        patch("builtins.print"):
                    classifier.return_value.recognize.side_effect = results
                    def read():
                        nonlocal index
                        index += 1
                        clock.return_value = float(index)
                        if index > len(results):
                            commands.put(("knowledge", "它吃什么"))
                            stopped.set()
                        return True, frame.copy()
                    camera.read.side_effect = read
                    preview = dialogue.Preview(enabled=True)
                    with self.assertRaisesRegex(RuntimeError, "Microphone capture ended"):
                        dialogue.camera_session(args, preview, commands, stopped, paused,
                                                speaker, knowledge, executor, motion=motion)
                expected_subject = None if clear else "cat"
                self.assertEqual(executor.submit.call_args.args[1:3], (expected_subject, "它吃什么"))
                self.assertEqual(knowledge.reset.call_args_list, [call("cat"), call(None)] if clear else [call("cat")])
                speaker.announce.assert_not_called()
                motion.request_dance.assert_not_called()

    def test_remote_driving_still_allows_recognition_and_questions(self):
        for command in ("animal", "knowledge"):
            with self.subTest(command=command):
                motion = Mock(enabled=False)
                motion.is_dancing.return_value = False
                preview, _, _, classifier, factory = self.run_camera(
                    command=command, motion=motion, remote_demo=True)
                motion.start.assert_called_once_with(require_start=False)
                motion.halt.assert_called_once()
                motion.request_dance.assert_not_called()
                motion.request_follow.assert_not_called()
                factory.assert_not_called()
                if command == "animal":
                    classifier.return_value.recognize.assert_called_once()
                    self.assertIn("手柄遥控", preview.state[0])
                else:
                    self.assertIn("大模型回答", preview.state[0])

    def test_remote_follow_command_never_creates_tracker(self):
        motion = Mock(enabled=False)
        motion.is_dancing.return_value = False
        preview, _, _, _, factory = self.run_camera(command="follow", motion=motion, remote_demo=True)
        factory.assert_not_called()
        motion.request_follow.assert_not_called()
        self.assertIn("禁用跟随", preview.state[0])

    def test_remote_cli_does_not_need_ball_model_or_follow_configuration(self):
        flags = ["--remote-demo", "--h60-port", "test", "--follow-config", "missing.json",
                 "--distance-config", "missing.json"]
        with patch.object(sys, "argv", ["dialogue", *flags]), \
                patch.object(dialogue, "load_key", return_value=""), \
                patch.object(dialogue, "Knowledge", side_effect=RuntimeError("checked-args")):
            with self.assertRaisesRegex(RuntimeError, "checked-args"):
                dialogue.main()

    def test_performance_measurement_uses_actual_elapsed_time(self):
        log = Mock()
        performance = dialogue.LoopPerformance(interval=0.1, log=log)
        performance.record(0, 0.01, 0.05)
        log.assert_not_called()
        performance.record(0.05, 0.06, 0.1)
        self.assertIn("20.0 帧/秒", log.call_args.args[0])
        self.assertIn("平均读取 10.0ms", log.call_args.args[0])
        self.assertIn("平均处理 40.0ms", log.call_args.args[0])
        performance.record(10, 10.01, 10.02)
        self.assertEqual(log.call_count, 1)

    def test_cli_defaults_to_headless_and_can_switch_to_debug(self):
        original = dialogue.argparse.ArgumentParser.parse_args
        for flags, expected in (([], False), (["--preview"], True),
                                (["--preview", "--no-preview"], False),
                                (["--no-preview", "--preview"], True)):
            captured = []
            def parse(parser, *args, **kwargs):
                result = original(parser, *args, **kwargs)
                captured.append(result)
                return result
            with patch.object(sys, "argv", ["dialogue", *flags]), \
                    patch.object(dialogue.argparse.ArgumentParser, "parse_args", parse), \
                    patch.object(dialogue, "load_key", return_value=""), \
                    patch.object(dialogue, "Knowledge", side_effect=RuntimeError("checked-args")):
                with self.assertRaisesRegex(RuntimeError, "checked-args"):
                    dialogue.main()
            self.assertEqual(captured[0].preview, expected)
