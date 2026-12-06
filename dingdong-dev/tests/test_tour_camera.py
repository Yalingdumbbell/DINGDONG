"""Walk the real camera supervisor through the complete tour with fake devices."""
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

SUBJECTS = dialogue.SUBJECTS
LANDMARK = "oriental pearl tower"
from dingdong.tour import GREETING, DEPARTURE, THINKING, THANKS, DANCE_INTRO, FAREWELL


class TourCameraTests(unittest.TestCase):
    def test_full_journey_keeps_spoken_cues_before_recognition_and_dance(self):
        commands, stopped, paused = SimpleQueue(), Event(), Event()
        state = dict(frame=0, busy_until=0, dance=None)
        schedule = {1: ("greeting", "叮咚你好"), 2: ("knowledge", "呢"),
                    3: ("tour_start", "我们今天逛逛上海吧"), 5: ("knowledge", "上"),
                    9: ("animal", "这是什么动物"), 16: ("knowledge", "它吃什么"),
                    18: ("tour_next", "谢谢叮咚"), 24: ("animal", "这是什么塔"),
                    20: ("knowledge", "为了不让你乱说话"),
                    31: ("knowledge", "它有多高"), 33: ("dance", "叮咚跳个舞吧"),
                    35: ("knowledge", "它吃什么")}
        spoken, inferred, dance_requests, colours = [], [], [], []
        speaker, motion, knowledge, executor = Mock(), Mock(), Mock(), Mock()
        speaker.failed = False
        speaker.busy.locked.side_effect = lambda: state["frame"] < state["busy_until"]
        def announce(text, recording=None):
            spoken.append((state["frame"], text))
            state["busy_until"] = state["frame"] + 1
            return True
        speaker.announce.side_effect = announce
        motion.is_dancing.side_effect = lambda: state["dance"] in ("pending", "running")
        motion.dance_outcome.side_effect = lambda: state["dance"]
        motion.expression_event.return_value = "idle"
        motion.describe.return_value = "手柄遥控"
        def dance(plan):
            dance_requests.append(state["frame"])
            state["dance"] = "pending"
            return True
        motion.request_dance.side_effect = dance
        motion.set_light.side_effect = lambda colour: colours.append((state["frame"], colour))
        executor.submit.return_value.done.return_value = True
        executor.submit.return_value.result.return_value = ("这是知识回答。", "DeepSeek")
        args = SimpleNamespace(model_dir=Path("unused"), camera="unused", animal_crop=.65,
                               animal_threshold=.65, remote_demo=True, tour=True, preview=False,
                               h60_rgb=True, calibrate_distance_mm=0, dance_config=Path("unused"))
        camera = Mock()
        camera.get.return_value = 30
        with patch.object(dialogue.time, "monotonic", return_value=0) as clock, \
                patch.object(dialogue, "Classifier") as classifier, \
                patch.object(dialogue, "Dance") as dance_type, \
                patch.object(dialogue.cv2, "VideoCapture", return_value=camera), \
                patch("builtins.print"):
            def read():
                state["frame"] += 1
                clock.return_value = float(state["frame"])
                if state["frame"] in schedule:
                    commands.put(schedule[state["frame"]])
                if state["frame"] == 35:
                    state["dance"] = "running"
                if state["frame"] == 36:
                    state["dance"] = "completed"
                if state["frame"] == 38:
                    stopped.set()
                return True, np.zeros((480, 640, 3), dtype=np.uint8)
            camera.read.side_effect = read
            def recognize(*args):
                inferred.append(state["frame"])
                return ("cat", .9) if state["frame"] < 20 else (LANDMARK, None)
            classifier.return_value.recognize.side_effect = recognize
            preview = dialogue.Preview(Mock(), enabled=False)
            with self.assertRaisesRegex(RuntimeError, "Microphone capture ended"):
                dialogue.camera_session(args, preview, commands, stopped, paused,
                                        speaker, knowledge, executor, motion=motion)
        self.assertEqual([text for _, text in spoken], [GREETING, DEPARTURE, THINKING,
                         SUBJECTS["cat"], "这是知识回答。", THANKS, THINKING,
                         SUBJECTS[LANDMARK], "这是知识回答。", DANCE_INTRO, FAREWELL])
        self.assertGreater(min(inferred), 4)
        self.assertTrue(all(index < 33 for index in inferred))
        self.assertEqual(dance_requests, [34])
        self.assertEqual(spoken[-1][0], 36)
        self.assertEqual(executor.submit.call_args_list[0].args[1], "cat")
        self.assertEqual(executor.submit.call_args_list[1].args[1], LANDMARK)
        self.assertEqual(executor.submit.call_count, 2)
        self.assertIn((4, (255, 105, 20)), colours)
        self.assertIn((8, (155, 255, 170)), colours)
        self.assertIn((1, (255, 192, 80)), colours)
        motion.close.assert_called_once()
