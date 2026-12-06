"""Regression for high-confidence frames being rejected by a short time window."""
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

from dingdong.tour import TourFlow, THINKING


class SlowRecognitionTests(unittest.TestCase):
    def run_scene(self, results, question_frame, end_frame, requests=None, question="它吃什么"):
        queue, stopped, paused = SimpleQueue(), Event(), Event()
        flow = TourFlow()
        flow.enabled, flow.phase = True, "travelling"
        state = dict(frame=0, busy_until=0)
        spoken, inferred = [], []
        speaker, knowledge, executor = Mock(), Mock(), Mock()
        speaker.failed = False
        speaker.busy.locked.side_effect = lambda: state["frame"] < state["busy_until"]
        def announce(text, recording=None):
            spoken.append((state["frame"], text))
            state["busy_until"] = state["frame"] + 1
            return True
        speaker.announce.side_effect = announce
        executor.submit.return_value.done.return_value = True
        executor.submit.return_value.result.return_value = ("这是本站回答。", "DeepSeek")
        args = SimpleNamespace(model_dir=Path("unused"), camera="unused", animal_crop=.65,
                               animal_threshold=.65, remote_demo=True, tour=True, tour_flow=flow,
                               preview=False, calibrate_distance_mm=0)
        camera = Mock()
        camera.get.return_value = 30
        observations = iter(results)
        requests = requests or {1: "叮咚这是什么动物呀"}
        with patch.object(dialogue.time, "monotonic", return_value=0) as clock, \
                patch.object(dialogue, "Classifier") as classifier, \
                patch.object(dialogue.cv2, "VideoCapture", return_value=camera), \
                patch("builtins.print"):
            def read():
                state["frame"] += 1
                clock.return_value = state["frame"] * 1.8
                if state["frame"] in requests:
                    text = requests[state["frame"]]
                    queue.put((dialogue.voice_command(text, tour=True), text))
                if state["frame"] == question_frame:
                    queue.put(("knowledge", question))
                if state["frame"] == end_frame:
                    stopped.set()
                return True, np.zeros((480, 640, 3), dtype=np.uint8)
            camera.read.side_effect = read
            def recognize(*args):
                inferred.append(state["frame"])
                clock.return_value += 1.4  # Real inference can exceed the original frame budget.
                return next(observations, (None, .1))
            classifier.return_value.recognize.side_effect = recognize
            with self.assertRaisesRegex(RuntimeError, "Microphone capture ended"):
                dialogue.camera_session(args, dialogue.Preview(enabled=False), queue, stopped, paused,
                                        speaker, knowledge, executor)
        return spoken, inferred, executor, flow

    def test_two_slow_animal_samples_are_introduced_and_open_qa(self):
        spoken, inferred, executor, flow = self.run_scene([("red panda", .99)] * 2, 6, 8)
        self.assertEqual(spoken[0][1], THINKING)
        self.assertEqual(spoken[1], (4, dialogue.SUBJECTS["red panda"]))
        self.assertEqual([frame for frame in inferred if frame <= 4], [3, 4])
        self.assertNotIn(dialogue.UNKNOWN, [text for _, text in spoken])
        self.assertEqual(executor.submit.call_args.args[1], "red panda")
        self.assertEqual(flow.phase, "dialogue")

    def test_unrecognized_samples_still_finish_without_opening_free_qa(self):
        spoken, _, executor, flow = self.run_scene([(None, .1)] * 10, 14, 16)
        self.assertEqual(spoken[1], (12, dialogue.UNKNOWN))
        executor.submit.assert_not_called()
        self.assertEqual(flow.phase, "travelling")

    def test_changing_label_still_requires_two_consecutive_animal_results(self):
        results = [("red panda", .99)] + [("cat", .99)] + [("red panda", .99)] * 2
        spoken, _, executor, _ = self.run_scene(results, 8, 10)
        self.assertEqual(spoken[1], (6, dialogue.SUBJECTS["red panda"]))
        self.assertEqual(executor.submit.call_args.args[1], "red panda")

    def test_landmark_uses_two_confirmations(self):
        subject = "oriental pearl tower"
        spoken, _, executor, _ = self.run_scene([(subject, None)] * 2, 6, 8)
        self.assertEqual(spoken[1], (4, dialogue.SUBJECTS[subject]))
        self.assertEqual(executor.submit.call_args.args[1], subject)

    def test_recorded_location_question_replaces_prior_animal_topic(self):
        tower = "oriental pearl tower"
        results = [("giant panda", .99)] * 2 + [(tower, None)] * 4
        spoken, _, executor, flow = self.run_scene(
            results, 13, 15, requests={1: "叮咚这是什么动物呀", 6: "今冬 就是 哪里"}, question="它有多高")
        self.assertEqual([text for _, text in spoken], [THINKING, dialogue.SUBJECTS["giant panda"],
                         THINKING, dialogue.SUBJECTS[tower], "这是本站回答。"])
        self.assertEqual(executor.submit.call_args.args[1], tower)
        self.assertEqual(flow.phase, "dialogue")
