import importlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

with patch.dict(sys.modules, {"cv2": Mock()}):
    dialogue = importlib.import_module("dingdong.animal_dialogue")

from dingdong.tour import TourFlow, GREETING, DEPARTURE, THINKING, THANKS, DANCE_INTRO, FAREWELL
from dingdong.tour_audio import cached_audio, TourCommentary
from dingdong.follow_motion import FollowMotion, FollowConfig
from dingdong.transport import Reply
from dingdong.lighting import COLOURS
from prepare_tour import prepare


class TourTests(unittest.TestCase):
    def test_fixed_utterances_route_only_in_tour_mode(self):
        for phrase, command in (("叮咚你好", "greeting"), ("京东 你好", "greeting"),
                                ("我们今天逛逛上海吧！", "tour_start"),
                                ("谢谢叮咚", "tour_next"), ("叮咚，跳个舞吧", "dance")):
            self.assertEqual(dialogue.voice_command(phrase, tour=True), command)
        self.assertEqual(dialogue.voice_command("叮咚你好"), "knowledge")
        for phrase in ("上海有什么好玩的", "你去过上海吗", "谢谢这个词是什么意思"):
            self.assertEqual(dialogue.voice_command(phrase, tour=True), "knowledge")

    def test_complete_tour_with_repeated_stations_and_exact_spoken_cues(self):
        tour = TourFlow()
        self.assertFalse(tour.enabled)
        self.assertEqual(tour.cue("greeting"), GREETING)
        self.assertEqual(tour.cue("tour_start"), DEPARTURE)
        self.assertFalse(tour.enabled)
        self.assertEqual(tour.speech_finished(), "begin")
        self.assertTrue(tour.enabled)
        for station in (1, 2, 3):
            self.assertEqual(tour.station, station)
            self.assertEqual(tour.cue("animal"), THINKING)
            self.assertEqual(tour.speech_finished(), "recognize")
            tour.recognized()
            self.assertEqual(tour.phase, "dialogue")
            self.assertEqual(tour.cue("tour_next"), THANKS)
            self.assertEqual(tour.speech_finished(), "next")
        self.assertEqual(tour.cue("dance"), DANCE_INTRO)
        self.assertFalse(tour.watch_dance)
        self.assertEqual(tour.speech_finished(), "dance")
        self.assertIsNone(tour.dance_finished("pending"))
        self.assertIsNone(tour.dance_finished("running"))
        self.assertEqual(tour.dance_finished("completed"), FAREWELL)
        self.assertFalse(tour.enabled)
        self.assertIsNone(tour.dance_finished("completed"))

    def test_cancelled_or_failed_dance_has_no_success_farewell(self):
        for outcome in ("cancelled", "failed"):
            tour = TourFlow()
            tour.cue("dance")
            tour.speech_finished()
            self.assertIsNone(tour.dance_finished(outcome))
            self.assertFalse(tour.watch_dance)

    def test_speech_failure_and_stop_cannot_launch_deferred_dance(self):
        tour = TourFlow()
        tour.cue("dance")
        self.assertIsNone(tour.speech_finished(failed=True))
        self.assertFalse(tour.watch_dance)
        tour.cue("dance")
        tour.cancel()
        self.assertIsNone(tour.speech_finished())
        tour.cue("tour_start")
        tour.speech_finished(failed=True)
        self.assertFalse(tour.enabled)

    def test_colours_and_success_duration(self):
        tour = TourFlow()
        self.assertEqual(COLOURS[tour.light_state(1, 0)], (255, 192, 80))
        tour.cue("tour_start")
        tour.speech_finished()
        self.assertEqual(COLOURS[tour.light_state(10, 0)], (255, 105, 20))
        tour.recognized()
        self.assertEqual(COLOURS[tour.light_state(12.49, 12.5)], (155, 255, 170))
        self.assertEqual(COLOURS[tour.light_state(12.5, 12.5)], (255, 192, 80))

    def test_rgb_only_never_arms_or_sends_wheel_control(self):
        link = Mock()
        link.set_rgb.return_value = Reply(0, 0, 0, 0)
        motion = FollowMotion("test", FollowConfig(), link_factory=lambda _: link,
                              remote_demo=True, enable_rgb=True, log=Mock())
        motion.tick(1)
        link.set_rgb.assert_called_with((255, 192, 80))
        motion.set_light((155, 255, 170))
        motion.tick(1.05)
        link.set_rgb.assert_called_with((155, 255, 170))
        link.arm.assert_not_called()
        link.control.assert_not_called()
        link.stop.assert_not_called()

    def test_unsupported_rgb_does_not_turn_into_a_motion_request(self):
        link = Mock()
        link.set_rgb.return_value = Reply(1, 0, 0, 0)
        motion = FollowMotion("test", FollowConfig(), link_factory=lambda _: link,
                              remote_demo=True, enable_rgb=True, log=Mock())
        motion.tick(1)
        motion.tick(2)
        link.set_rgb.assert_called_once()
        self.assertFalse(motion.enabled)
        link.arm.assert_not_called()

    def test_fixed_tide_audio_is_cached_and_voice_specific(self):
        with TemporaryDirectory() as directory, patch("dingdong.tour_audio.cloud_speech", return_value=b"\0\1" * 100) as cloud:
            cached_audio(GREETING, "tide", directory)
            cached_audio(GREETING, "tide", directory)
            self.assertEqual(cloud.call_count, 1)
            cached_audio(GREETING, "stella", directory)
            self.assertEqual(cloud.call_count, 2)

    def test_prepare_preserves_tuning_and_updates_eye_urls_with_backup(self):
        with TemporaryDirectory() as directory:
            root, previous = Path(directory) / "remote", Path(directory) / "previous"
            root.mkdir(); previous.mkdir()
            (root / "dance_config.json").write_bytes(b"custom dance")
            (previous / "dance_config.json").write_bytes(b"old dance")
            (previous / "ball_distance.json").write_bytes(b"custom distance")
            (root / "eye_config.json").write_text(json.dumps({"devices": ["http://old"], "events": {"dance": "joy"}}))
            with patch("builtins.print"):
                prepare(root, previous)
            self.assertEqual((root / "dance_config.json").read_bytes(), b"custom dance")
            self.assertEqual((root / "ball_distance.json").read_bytes(), b"custom distance")
            eyes = json.loads((root / "eye_config.json").read_text())
            self.assertEqual(eyes["devices"], ["http://10.47.81.173", "http://10.47.81.52"])
            self.assertEqual(eyes["events"], {"dance": "joy"})
            self.assertEqual(len(list(root.glob("eye_config.before-tour-*.json"))), 1)

    def test_cached_phrase_playback_failure_releases_busy_lock(self):
        with TemporaryDirectory() as directory:
            speaker = TourCommentary("device", Mock(), engine="deepseek", cache_dir=directory)
            speaker.busy.acquire()
            with patch("dingdong.tour_audio.cached_audio", side_effect=OSError("offline")):
                speaker._play(GREETING, None)
            self.assertTrue(speaker.failed)
            self.assertFalse(speaker.busy.locked())
