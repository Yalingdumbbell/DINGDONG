import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from dingdong.core import Pose
from dingdong.dance import Dance
from dingdong.follow_motion import FollowConfig, FollowMotion
from dingdong.transport import Reply


class DanceTests(unittest.TestCase):
    def config(self):
        return json.loads((Path(__file__).resolve().parents[1] / "dance_config.json").read_text(encoding="utf-8"))

    def test_choreography_wheel_directions(self):
        expected = [(60, -60), (-60, 60), (30, 60), (60, 30),
                    (60, -60), (60, 60), (-60, -60)]
        actual = []
        for index in range(1, 5):
            plan = Dance(self.config(), index)
            item = plan.stages[0][1]
            start = 0
            for move in item["moves"]:
                pose, _ = plan.sample(start + move["seconds"] / 2)
                actual.append((pose.left, pose.right))
                start += move["seconds"] + item["pause_seconds"]
        self.assertEqual(actual, expected)

    def test_boundary_pause_end_and_servo_bounds(self):
        plan = Dance(self.config())
        for i in range(round(plan.duration * 100)):
            pose, _ = plan.sample(i / 100)
            self.assertLessEqual(max(abs(pose.left), abs(pose.right)), 120)
            self.assertLessEqual(abs(pose.yaw), 20)
            self.assertEqual(pose.pitch, 0)
            pose.pack()
        first = plan.stages[0][1]
        pose, _ = plan.sample(first["moves"][0]["seconds"] + 0.05)
        self.assertEqual((pose.left, pose.right), (0, 0))
        self.assertEqual(plan.sample(0)[0], Pose(mask=3))
        self.assertIsNone(plan.sample(plan.duration)[0])

    def test_invalid_tuning_is_rejected(self):
        for field, value in (("repeat", 0), ("repeat", True), ("yaw_degrees", 61),
                             ("head_period_seconds", 0), ("pitch_degrees", 21),
                             ("ramp_seconds", float("nan")), ("moves", None)):
            config = self.config()
            config["stages"][0][field] = value
            with self.assertRaises(ValueError):
                Dance(config)
        config = self.config()
        config["stages"][0]["moves"][0]["left_mm_s"] = 121
        with self.assertRaises(ValueError):
            Dance(config)

    def test_requested_sequence_and_exact_durations(self):
        plan = Dance(self.config())
        self.assertEqual([index for index, _, _ in plan.stages], [1, 2, 3, 4, 3, 4])
        self.assertEqual([duration for _, _, duration in plan.stages], [3, 4, 1.5, 1.5, 1.5, 1.5])
        self.assertEqual(plan.duration, 13)
        elapsed = 0
        for index, _, duration in plan.stages:
            self.assertTrue(plan.sample(elapsed + 0.01)[1].startswith(f"第{index}段"))
            elapsed += duration
        self.assertIsNone(plan.sample(13)[0])
        self.assertEqual(Dance(self.config(), 3).duration, 1.5)

    def test_old_configs_and_invalid_sequence(self):
        config = self.config()
        del config["sequence"]
        self.assertEqual([i for i, _, _ in Dance(config).stages], [1, 2, 3, 4])
        for sequence in ([], [0], [5], [True], "1234", [1] * 17):
            config["sequence"] = sequence
            with self.assertRaises(ValueError):
                Dance(config)

    def motion(self):
        motion = FollowMotion("test", FollowConfig(), log=Mock())
        motion.enabled = True
        motion.link = Mock()
        motion.link.control.return_value = Reply(0, 1, 0, 0)
        return motion

    def test_authorization_and_replacement_of_follow(self):
        motion = self.motion()
        motion.enabled = False
        self.assertFalse(motion.request_dance(Dance(self.config())))
        motion.enabled = True
        motion.request_follow()
        with patch("dingdong.follow_motion.time.monotonic", return_value=100):
            self.assertTrue(motion.request_dance(Dance(self.config())))
        self.assertFalse(motion.following)
        motion.heartbeat(100.2)
        pose = motion._pose(100.2)
        self.assertGreater(pose.left, 0)
        self.assertLess(pose.right, 0)

    def test_stale_camera_or_scheduler_cancels_dance_permanently(self):
        motion = self.motion()
        with patch("dingdong.follow_motion.time.monotonic", return_value=100):
            motion.request_dance(Dance(self.config()))
        motion.heartbeat(100)
        self.assertEqual(motion._pose(100.5), Pose(mask=3))
        self.assertIsNone(motion.dance)
        motion.heartbeat(100.6)
        pose = motion._pose(100.6)
        self.assertEqual((pose.left, pose.right), (0, 0))

    def test_stop_manual_takeover_and_follow_cancel_dance(self):
        for action in ("halt", "request_follow", "manual"):
            motion = self.motion()
            motion.request_dance(Dance(self.config()))
            if action == "manual":
                motion.link.control.return_value = Reply(2, 0, 0, 0)
                motion.tick(100)
                motion.link.stop.assert_not_called()
            else:
                getattr(motion, action)()
            self.assertIsNone(motion.dance)

    def test_duplicate_request_preserves_start_and_plan(self):
        motion = self.motion()
        plan = Dance(self.config())
        with patch("dingdong.follow_motion.time.monotonic", return_value=100):
            motion.request_dance(plan)
        with patch("dingdong.follow_motion.time.monotonic", return_value=101):
            self.assertTrue(motion.request_dance(Dance(self.config(), 2)))
        self.assertEqual(motion.dance, (plan, 100))

    def test_dance_uses_supervisor_time_but_follow_requires_fresh_capture(self):
        motion = self.motion()
        with patch("dingdong.follow_motion.time.monotonic", return_value=100):
            motion.request_dance(Dance(self.config()))
        motion.heartbeat(99.8, control_time=100.1)
        self.assertGreater(motion._pose(100.2).left, 0)
        motion.request_follow()
        motion.observe((0, 0.05), 99.8)
        self.assertEqual(motion._pose(100.2), Pose(mask=1))

    def test_complete_routine_reports_each_stage_without_restarting(self):
        motion = self.motion()
        with patch("dingdong.follow_motion.time.monotonic", return_value=100):
            motion.request_dance(Dance(self.config()))
        for step in range(261):
            now = 100 + step / 20
            motion.heartbeat(now - 0.03, control_time=now)
            motion.tick(now)
        messages = [call.args[0] for call in motion.log.call_args_list]
        stages = [message.split("第", 1)[1][0] for message in messages
                  if message.startswith("舞蹈进度")]
        self.assertEqual(stages, list("123434"))
        self.assertEqual(messages[-1], "舞蹈结束，全部动作已完成")
        self.assertFalse(motion.is_dancing())
        self.assertEqual(motion.link.control.call_args.args[0], Pose(mask=3))

    def test_scheduler_timeout_and_manual_takeover_report_different_reasons(self):
        motion = self.motion()
        motion.request_dance(Dance(self.config()))
        motion.heartbeat(100)
        motion._pose(100.5)
        self.assertIn("主程序心跳超时", motion.log.call_args.args[0])
        with patch("dingdong.follow_motion.time.monotonic", return_value=100):
            motion.request_dance(Dance(self.config()))
        motion.heartbeat(100)
        motion.link.control.return_value = Reply(2, 0, 0, 0)
        motion.tick(100)
        self.assertTrue(any("H60 已退出控制" in str(call)
                            for call in motion.log.call_args_list))
