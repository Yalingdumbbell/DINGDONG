import importlib
import json
from pathlib import Path
from queue import SimpleQueue
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

with patch.dict(sys.modules, {"cv2": Mock()}):
    dialogue = importlib.import_module("dingdong.animal_dialogue")

from dingdong.tour import TourFlow, THANKS
from dingdong.tour_audio import TourCommentary


class FlexibleTourTests(unittest.TestCase):
    def test_natural_thanks_phrases_close_the_station(self):
        for text in ("谢谢你叮咚", "叮咚谢谢你", "好的，谢谢你，叮咚！", "谢谢您叮咚",
                     "谢谢你啊叮咚", "谢谢你叮咚我们去下一站吧", "多谢你叮咚", "感谢你叮咚"):
            with self.subTest(text=text):
                self.assertEqual(dialogue.voice_command(text, tour=True), "tour_next")
        for text in ("谢谢是什么意思", "他说谢谢你叮咚是什么意思", "不要说谢谢"):
            self.assertNotEqual(dialogue.voice_command(text, tour=True), "tour_next")

    def test_thanks_has_priority_during_active_recognition_and_dialogue(self):
        for phase in ("travelling", "recognizing", "dialogue"):
            flow = TourFlow()
            flow.enabled, flow.phase = True, phase
            flow.pending = "recognize" if phase == "recognizing" else None
            self.assertEqual(flow.route("tour_next", "谢谢你叮咚", "cat"), "tour_next")
            self.assertEqual(flow.cue("tour_next"), THANKS)
            self.assertIsNone(flow.route("knowledge", "它吃什么", "cat"))
            self.assertIsNone(flow.route("tour_next", "谢谢你叮咚", "cat"))
            flow.speech_finished()
            self.assertEqual(flow.phase, "travelling")
            self.assertTrue(flow.enabled)

    def test_dance_colours_cycle_every_half_second_then_restore_default(self):
        flow = TourFlow()
        flow.cue("dance"); flow.speech_finished()
        self.assertEqual([flow.light_state(t, 1000) for t in (10, 10.49, 10.5, 11, 11.5)],
                         ["idle", "idle", "correct", "tracking", "idle"])
        flow.dance_finished("completed")
        self.assertEqual(flow.light_state(1001, 0), "idle")

    def test_retired_audio_job_cannot_play_or_release_new_audio_lock(self):
        with TemporaryDirectory() as directory:
            speaker = TourCommentary("device", Mock(), engine="deepseek", cache_dir=directory)
            old_busy = speaker.busy
            old_busy.acquire()
            old_generation = speaker.generation
            speaker.interrupt()
            speaker.busy.acquire()
            with patch("dingdong.tour_audio.cached_audio", return_value=b"\0\1" * 100), \
                    patch("dingdong.tour_audio.subprocess.Popen") as player:
                speaker._play_job(THANKS, None, old_generation, old_busy)
            player.assert_not_called()
            self.assertFalse(old_busy.locked())
            self.assertTrue(speaker.busy.locked())
            self.assertFalse(speaker.failed)
            speaker.busy.release()

    def test_interrupt_stops_current_audio_process(self):
        with TemporaryDirectory() as directory:
            speaker = TourCommentary("device", Mock(), cache_dir=directory)
            player = Mock()
            speaker.player = player
            speaker.interrupt()
            player.terminate.assert_called_once()
            player.wait.assert_called_once()
            self.assertIsNone(speaker.player)

    def test_current_cached_and_dynamic_speech_play_pcm_and_release_lock(self):
        for phrase in (THANKS, "这是新的知识回答。"):
            with self.subTest(phrase=phrase), TemporaryDirectory() as directory:
                speaker = TourCommentary("device", Mock(), engine="deepseek", voice="tide", cache_dir=directory)
                speaker.busy.acquire()
                player = Mock(returncode=0)
                player.communicate.return_value = (None, b"")
                pcm = b"\0\1" * 100
                with patch("dingdong.tour_audio.cached_audio", return_value=pcm) as cached, \
                        patch("dingdong.tour_audio.cloud_speech", return_value=pcm) as cloud, \
                        patch("dingdong.tour_audio.subprocess.Popen", return_value=player) as launch:
                    speaker._play(phrase, None)
                launch.assert_called_once()
                player.communicate.assert_called_once_with(input=pcm, timeout=90)
                self.assertFalse(speaker.failed)
                self.assertFalse(speaker.busy.locked())
                self.assertEqual(cached.called, phrase == THANKS)
                self.assertEqual(cloud.called, phrase != THANKS)

    def test_thanks_can_be_heard_while_waiting_for_answer_or_playback(self):
        flow = TourFlow()
        flow.enabled, flow.phase = True, "dialogue"
        stopped, paused, queue = Event(), Event(), SimpleQueue()
        paused.set()
        recorder, recognizer, scripted = Mock(), Mock(), Mock()
        recorder.stdout.read.side_effect = [b"\0\0" * 1600, b"\0\0" * 1600, b""]
        scripted.AcceptWaveform.return_value = True
        scripted.Result.side_effect = [json.dumps({"text": "谢谢你"}), json.dumps({"text": "谢谢 你 叮咚"})]
        with patch("builtins.print"):
            dialogue.listen(recorder, recognizer, queue, stopped, paused, tour=True,
                            flow=flow, script_recognizer=scripted)
        self.assertEqual(queue.get()[0], "tour_next")
        self.assertTrue(queue.empty())
        recognizer.AcceptWaveform.assert_not_called()

    def test_thanks_abandons_pending_answer_and_does_not_replay_it(self):
        flow = TourFlow()
        flow.enabled, flow.phase = True, "dialogue"
        stopped, paused, queue = Event(), Event(), SimpleQueue()
        state = dict(frame=0, busy_until=0)
        knowledge, speaker, executor, motion = Mock(), Mock(), Mock(), Mock()
        speaker.failed = False
        speaker.busy.locked.side_effect = lambda: state["frame"] < state["busy_until"]
        spoken = []
        def announce(text, recording=None):
            spoken.append(text)
            state["busy_until"] = state["frame"] + 1
        speaker.announce.side_effect = announce
        future = executor.submit.return_value
        future.done.return_value = False
        motion.is_dancing.return_value = False
        args = SimpleNamespace(model_dir=Path("unused"), camera="unused", animal_crop=.65,
                               animal_threshold=.65, remote_demo=True, tour=True, tour_flow=flow,
                               preview=False, calibrate_distance_mm=0)
        camera = Mock()
        camera.get.return_value = 30
        # First explicitly identify cat to open station QA, then interrupt the network request.
        flow.phase = "travelling"
        with patch.object(dialogue.time, "monotonic", return_value=0) as clock, \
                patch.object(dialogue, "Classifier") as classifier, \
                patch.object(dialogue.cv2, "VideoCapture", return_value=camera), \
                patch("builtins.print"):
            def read():
                state["frame"] += 1
                clock.return_value = float(state["frame"])
                schedule = {1: ("animal", "看看这个"), 6: ("knowledge", "它吃什么"),
                            7: ("tour_next", "谢谢你叮咚")}
                if state["frame"] in schedule:
                    queue.put(schedule[state["frame"]])
                if state["frame"] == 10:
                    stopped.set()
                return True, np.zeros((480, 640, 3), dtype=np.uint8)
            camera.read.side_effect = read
            classifier.return_value.recognize.return_value = ("cat", .99)
            with self.assertRaisesRegex(RuntimeError, "Microphone capture ended"):
                dialogue.camera_session(args, dialogue.Preview(enabled=False), queue, stopped, paused,
                                        speaker, knowledge, executor, motion=motion)
        future.cancel.assert_called_once()
        future.result.assert_not_called()
        speaker.interrupt.assert_called_once()
        self.assertEqual(spoken[-1], THANKS)
        self.assertEqual(flow.phase, "travelling")
        self.assertEqual(executor.submit.call_count, 1)
