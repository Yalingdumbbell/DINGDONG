"""Voice dance scheduling without camera, serial or network hardware."""
import importlib
from pathlib import Path
from queue import SimpleQueue
import sys
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

with patch.dict(sys.modules, {"cv2": Mock()}):
    dialogue = importlib.import_module("dingdong.animal_dialogue")


class DanceSpeechTests(unittest.TestCase):
    def test_photo_requests_and_observed_asr_fragment_start_camera_recognition(self):
        for text in ("张 照片", "叮咚看这张照片", "京东 看一下照片", "识别一下图片",
                     "看看这个", "这是什么动物呀", "这张照片是什么", "这张图片上有什么动物",
                     "帮我识别一下这张照片", "看看图片", "我们到了", "这是什么塔"):
            with self.subTest(text=text):
                self.assertEqual(dialogue.voice_command(text), "animal")

    def test_ordinary_photo_questions_do_not_restart_recognition(self):
        for text in ("照片怎么拍", "你喜欢这张照片吗", "这张照片是谁拍的", "东方明珠有多高",
                     "它吃什么", "熊猫会跳舞吗", "介绍一下摄影", "拍张照片"):
            with self.subTest(text=text):
                self.assertEqual(dialogue.voice_command(text), "knowledge")

    def test_observed_photo_fragment_reaches_local_classifier(self):
        self.run_camera_frame(dialogue.voice_command("张 照片")).recognize.assert_called_once()

    def test_image_question_tolerates_deictic_substitution_and_repeated_words(self):
        for text in ("叮咚 就是 是 什么 动物 呀", "京东 就是 什么 动物", "丁冬 这 是 是 什么 动物 呀",
                     "叮咚 这个 是 什么 小动物 啊", "叮咚 这 是 一只 什么 动物 呀",
                     "请问 这 是 什么 建筑", "你看看 这 是 什么 塔 呀", "是 什么 动物 呀",
                     "叮咚 就是 是 什么 动物 呀 啊"):
            with self.subTest(text=text):
                self.assertEqual(dialogue.voice_command(text), "animal")

    def test_animal_facts_and_motor_requests_are_not_consumed_by_image_tolerance(self):
        for text in ("老虎是什么动物", "熊猫是一种什么动物", "什么动物吃竹子", "为什么动物要睡觉",
                     "叮咚你是什么动物", "猫的照片怎么拍", "这是什么动物的食物"):
            with self.subTest(text=text):
                self.assertEqual(dialogue.voice_command(text), "knowledge")
        self.assertEqual(dialogue.voice_command("叮咚停一下"), "stop")
        self.assertEqual(dialogue.voice_command("叮咚跳个舞"), "dance")

    def test_observed_repeated_image_question_reaches_classifier(self):
        command = dialogue.voice_command("叮咚 就是 是 什么 动物 呀")
        self.run_camera_frame(command).recognize.assert_called_once()

    def test_observed_asr_alias_requires_wake_word_and_complete_command(self):
        self.assertEqual(dialogue.voice_command("叮咚 跳 个 我"), "dance")
        for text in ("跳个我", "熊猫会跳舞吗", "叮咚你为什么跳个我"):
            self.assertEqual(dialogue.voice_command(text), "knowledge")

    def test_question_waits_until_dance_and_playback_have_finished(self):
        gate = dialogue.DanceSpeechGate(log=Mock())
        self.assertEqual(gate.route("knowledge", "熊猫吃什么", dancing=True), (None, ""))
        self.assertEqual(gate.route(None, "", dancing=True), (None, ""))
        self.assertEqual(gate.route(None, "", dancing=False, ready=False), (None, ""))
        self.assertEqual(gate.route(None, "", dancing=False), ("knowledge", "熊猫吃什么"))
        self.assertEqual(gate.route(None, "", dancing=False), (None, ""))

    def test_duplicate_dance_does_not_restart_or_erase_pending_question(self):
        gate = dialogue.DanceSpeechGate(log=Mock())
        gate.route("knowledge", "你喜欢跳舞吗", dancing=True)
        self.assertEqual(gate.route("dance", "叮咚跳个舞", dancing=True), (None, ""))
        self.assertEqual(gate.pending, "你喜欢跳舞吗")

    def test_stop_and_explicit_mode_changes_clear_pending_question(self):
        for command in ("stop", "follow", "animal"):
            gate = dialogue.DanceSpeechGate(log=Mock())
            gate.route("knowledge", "你叫什么", dancing=True)
            self.assertEqual(gate.route(command, "指令", dancing=True), (command, "指令"))
            self.assertIsNone(gate.pending)

    def test_only_latest_question_is_kept(self):
        gate = dialogue.DanceSpeechGate(log=Mock())
        gate.route("knowledge", "第一个问题", dancing=True)
        gate.route("knowledge", "第二个问题", dancing=True)
        self.assertEqual(gate.route(None, "", dancing=False), ("knowledge", "第二个问题"))

    def run_camera_frame(self, command=None):
        stopped = Event()
        commands = SimpleQueue()
        if command:
            commands.put((command, "叮咚这是什么动物"))
        camera = Mock()
        camera.get.return_value = 30
        def read():
            stopped.set()
            return True, np.zeros((480, 640, 3), dtype=np.uint8)
        camera.read.side_effect = read
        classifier = Mock()
        classifier.recognize.return_value = (None, 0.1)
        args = SimpleNamespace(model_dir=Path("unused"), animal_crop=0.65,
                               camera="unused", animal_threshold=0.65,
                               calibrate_distance_mm=0)
        preview = Mock(eyes=None, state=("", ""), source="")
        with patch.object(dialogue, "Classifier", return_value=classifier), \
                patch.object(dialogue.cv2, "VideoCapture", return_value=camera), \
                patch.object(dialogue, "show_result"), patch("builtins.print"):
            with self.assertRaisesRegex(RuntimeError, "Microphone capture ended"):
                dialogue.camera_session(args, preview, commands, stopped,
                                        Event(), Mock(), Mock(), Mock())
        camera.release.assert_called_once()
        return classifier

    def test_idle_camera_does_not_run_unrequested_inference(self):
        self.run_camera_frame().recognize.assert_not_called()

    def test_explicit_image_request_still_runs_inference(self):
        self.run_camera_frame("animal").recognize.assert_called_once()
