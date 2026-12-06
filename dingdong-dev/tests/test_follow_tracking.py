"""Reject retained tracker predictions when the current frame has no ball."""
import importlib
import io
import sys
import unittest
from queue import SimpleQueue
from threading import Event
from unittest.mock import Mock, patch

import numpy as np

# These checks exercise policy and geometry, without camera hardware or OpenCV.
with patch.dict(sys.modules, {"cv2": Mock()}):
    dialogue = importlib.import_module("dingdong.animal_dialogue")


class FollowTrackingTests(unittest.TestCase):
    def test_arbitrary_speech_is_routed_without_identification(self):
        for text in ("在 四川 的 明星 熊猫 有 哪些", "再讲讲它的故事", "我想了解它的习性", "介绍一下熊猫花花"):
            self.assertEqual(dialogue.voice_command(text), "knowledge")
        for text in ("你好", "给我讲个笑话", "介绍一下上海的历史", "今天心情不错", "在四川的明星熊猫有哪些"):
            self.assertEqual(dialogue.voice_command(text), "knowledge")

    def test_conversation_keeps_controls_and_explicit_new_image_requests(self):
        for text, expected in (("叮咚停一下", "stop"), ("叮咚跟我走", "follow"),
                               ("叮咚跳个舞", "dance"), ("看看这个", "animal")):
            self.assertEqual(dialogue.voice_command(text), expected)
        self.assertEqual(dialogue.voice_command("熊猫会跳舞吗"), "knowledge")
        self.assertEqual(dialogue.voice_command("它会跟着我吗"), "knowledge")
        self.assertEqual(dialogue.voice_command("你说的停一下是什么意思"), "knowledge")

    def test_recognition_thread_forwards_an_unprepared_question(self):
        recorder = Mock(stdout=io.BytesIO(bytes(3200)))
        recognizer = Mock()
        recognizer.AcceptWaveform.return_value = True
        recognizer.Result.return_value = '{"text":"在四川的明星熊猫有哪些"}'
        commands = SimpleQueue()
        with patch("builtins.print"):
            dialogue.listen(recorder, recognizer, commands, Event(), Event())
        self.assertEqual(commands.get_nowait()[0], "knowledge")

    def test_empty_speech_does_not_trigger_dialogue(self):
        self.assertIsNone(dialogue.voice_command(" ，。 "))

    def test_followup_answer_is_spoken_and_listening_stays_paused_during_playback(self):
        preview = dialogue.Preview()
        speaker = Mock(failed=False)
        paused = Event()
        with patch("builtins.print"):
            dialogue.speak_reply(preview, speaker, paused, "主要生活在四川等地", "资料文件")
        speaker.announce.assert_called_once_with("主要生活在四川等地", None)
        self.assertTrue(paused.is_set())
        self.assertEqual(preview.state[1], "主要生活在四川等地")
        self.assertEqual(preview.source, "资料文件")

    def test_model_answer_and_visual_intro_select_expression_without_changing_speech(self):
        eyes = Mock()
        preview = dialogue.Preview(eyes)
        speaker = Mock(failed=False)
        with patch("builtins.print"):
            dialogue.speak_reply(preview, speaker, Event(), "它很可爱", "DeepSeek")
        eyes.speaking.assert_called_once_with("它很可爱", error=False)
        speaker.announce.assert_called_once_with("它很可爱", None)
        with patch("builtins.print"):
            dialogue.speak_reply(preview, speaker, Event(), "这是大熊猫", expression="recognized")
        eyes.activity.assert_called_with("recognized")

    def test_voice_transcript_is_logged_and_command_queued(self):
        recorder = Mock(stdout=io.BytesIO(bytes(3200)))
        recognizer = Mock()
        recognizer.AcceptWaveform.return_value = True
        recognizer.Result.return_value = '{"text":"叮咚跟我走"}'
        commands = SimpleQueue()
        stopped = Event()
        with patch("builtins.print") as log:
            dialogue.listen(recorder, recognizer, commands, stopped, Event())
        self.assertEqual(commands.get_nowait(), ("follow", "叮咚跟我走"))
        self.assertTrue(stopped.is_set())
        self.assertTrue(any("语音识别" in str(call) for call in log.call_args_list))

    def test_playback_audio_does_not_trigger_command(self):
        recorder = Mock(stdout=io.BytesIO(bytes(3200)))
        recognizer = Mock()
        paused = Event()
        paused.set()
        commands = SimpleQueue()
        with patch("builtins.print"):
            dialogue.listen(recorder, recognizer, commands, Event(), paused)
        recognizer.Reset.assert_called_once()
        recognizer.AcceptWaveform.assert_not_called()
        self.assertTrue(commands.empty())

    def preview(self):
        with patch.object(dialogue, "create_tracker"):
            preview = dialogue.BallPreview(None, 30)
        track = Mock(tlbr=(300, 200, 340, 240), track_id=1, score=0.9)
        preview.tracker.update.return_value = [track]
        return preview

    def test_stable_current_detection_produces_observation(self):
        preview = self.preview()
        detection = np.array([[300, 200, 340, 240, 0.9]])
        with patch.object(dialogue, "detect_tennis_balls", return_value=detection):
            for _ in range(3):
                preview.update(np.zeros((480, 640, 3), dtype=np.uint8))
                self.assertIsNone(preview.observation)
            preview.update(np.zeros((480, 640, 3), dtype=np.uint8))
        self.assertEqual(preview.observation, (0, 0.0625))

    def test_retained_track_without_detection_cannot_drive(self):
        preview = self.preview()
        preview.matches, preview.track_id = 20, 1
        with patch.object(dialogue, "detect_tennis_balls", return_value=np.empty((0, 5))):
            preview.update(np.zeros((480, 640, 3), dtype=np.uint8))
        self.assertIsNone(preview.observation)
        self.assertEqual(preview.matches, 0)

    def test_accepted_geometry_is_not_rejected_by_tracker_score_gate(self):
        preview = self.preview()
        detection = np.array([[300, 200, 340, 240, 0.40]], dtype=np.float32)
        with patch.object(dialogue, "detect_tennis_balls", return_value=detection):
            preview.update(np.zeros((480, 640, 3), dtype=np.uint8))
        sent = preview.tracker.update.call_args.args[0]
        self.assertGreaterEqual(float(sent[0, 4]), 0.64)
        self.assertAlmostEqual(float(detection[0, 4]), 0.4, places=5)

    def test_unrelated_old_track_does_not_hide_current_ball(self):
        preview = self.preview()
        preview.tracker.update.return_value.append(Mock(tlbr=(0, 0, 40, 40), track_id=2, score=0.9))
        detection = np.array([[300, 200, 340, 240, 0.7]])
        with patch.object(dialogue, "detect_tennis_balls", return_value=detection):
            for _ in range(4):
                preview.update(np.zeros((480, 640, 3), dtype=np.uint8))
        self.assertEqual(preview.observation, (0, 0.0625))

    def test_multiple_candidates_still_stop(self):
        preview = self.preview()
        preview.matches, preview.track_id = 20, 1
        detection = np.array([[300, 200, 340, 240, 0.7], [350, 200, 390, 240, 0.7]])
        with patch.object(dialogue, "detect_tennis_balls", return_value=detection):
            preview.update(np.zeros((480, 640, 3), dtype=np.uint8))
        self.assertIsNone(preview.observation)

    def test_ambiguous_overlapping_tracks_still_stop(self):
        preview = self.preview()
        preview.tracker.update.return_value.append(Mock(tlbr=(302, 202, 342, 242), track_id=2, score=0.9))
        detection = np.array([[300, 200, 340, 240, 0.7]])
        with patch.object(dialogue, "detect_tennis_balls", return_value=detection):
            preview.update(np.zeros((480, 640, 3), dtype=np.uint8))
        self.assertIsNone(preview.observation)

    def test_unrelated_detection_cannot_refresh_old_track(self):
        preview = self.preview()
        preview.matches, preview.track_id = 20, 1
        with patch.object(dialogue, "detect_tennis_balls", return_value=np.array([[0, 0, 40, 40, 0.9]])):
            preview.update(np.zeros((480, 640, 3), dtype=np.uint8))
        self.assertIsNone(preview.observation)

    def test_voice_switching(self):
        self.assertEqual(dialogue.voice_command("Dindong，跟我走"), "follow")
        self.assertEqual(dialogue.voice_command("叮咚，跟我走，停一下"), "stop")
        self.assertEqual(dialogue.voice_command("看看这个"), "animal")
        self.assertEqual(dialogue.voice_command("我们到了"), "animal")
        self.assertEqual(dialogue.voice_command("叮咚跳个舞"), "dance")
        self.assertEqual(dialogue.voice_command("停止跳舞"), "stop")
        self.assertEqual(dialogue.voice_command("别跳了"), "stop")
        self.assertEqual(dialogue.voice_command("它的呢"), "knowledge")
        self.assertEqual(dialogue.voice_command("它来自四川吗"), "knowledge")
