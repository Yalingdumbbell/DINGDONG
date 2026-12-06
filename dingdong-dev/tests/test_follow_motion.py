"""Ownership and stop behaviour without serial hardware or OpenCV."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from dingdong.core import Pose
from dingdong.follow_motion import FollowConfig, FollowMotion, wheel_target
from dingdong.transport import GamepadRequest, Reply


class FollowMotionTests(unittest.TestCase):
    def motion(self, **options):
        config = FollowConfig(nod_degrees=0, **options)
        link = Mock()
        link.gamepad_request.return_value = GamepadRequest(0, 0, 2, True)
        link.accept_request.return_value = Reply(0, 1, 0, 0)
        link.control.return_value = Reply(0, 1, 0, 0)
        motion = FollowMotion("test", config, link_factory=lambda _: link, log=Mock())
        return motion, link

    def test_voice_alone_cannot_arm(self):
        motion, link = self.motion()
        self.assertFalse(motion.request_follow())
        link.arm.assert_not_called()
        link.accept_request.assert_not_called()

    def test_start_authorization_does_not_start_wheels(self):
        motion, link = self.motion()
        motion.tick(1)
        link.accept_request.assert_called_once_with(2)
        self.assertTrue(motion.enabled)
        self.assertFalse(motion.following)
        self.assertEqual(link.control.call_args.args[0], Pose(mask=0))

    def test_no_ball_never_moves(self):
        motion, link = self.motion()
        motion.tick(1)
        motion.request_follow()
        motion.tick(1.05)
        self.assertEqual(link.control.call_args.args[0].left, 0)

    def test_eye_state_follows_motor_ownership_and_current_camera_observation(self):
        motion, link = self.motion()
        self.assertEqual(motion.expression_event(1), "error")
        motion.tick(1)
        self.assertEqual(motion.expression_event(1), "idle")
        motion.request_follow()
        self.assertEqual(motion.expression_event(1), "searching")
        motion.observe((0, .05), 1)
        self.assertEqual(motion.expression_event(1.1), "follow")
        self.assertEqual(motion.expression_event(2), "searching")
        motion.dance = (Mock(), 2)
        self.assertEqual(motion.expression_event(2), "dance")
        motion.halt()
        self.assertEqual(motion.expression_event(2), "idle")

    def test_motion_ramps_and_is_capped(self):
        motion, link = self.motion()
        motion.tick(1)
        motion.request_follow()
        for index in range(30):
            now = 1.05 + index * 0.05
            motion.observe((0, 0.04), now)
            motion.tick(now)
        speeds = [call.args[0].left for call in link.control.call_args_list]
        self.assertEqual(max(speeds), 60)
        self.assertTrue(all(0 <= b - a <= 5 for a, b in zip(speeds, speeds[1:])))

    def test_lost_ball_stops_without_deceleration_delay(self):
        motion, link = self.motion()
        motion.tick(1)
        motion.request_follow()
        motion.left = motion.right = 60
        motion.observe(None, 1.1)
        motion.tick(1.1)
        self.assertEqual(link.control.call_args.args[0].left, 0)

    def test_camera_stall_stops_despite_last_valid_ball(self):
        motion, link = self.motion()
        motion.tick(1)
        motion.request_follow()
        motion.observe((0, 0.04), 1)
        motion.left = motion.right = 60
        motion.tick(1.3)
        self.assertEqual(link.control.call_args.args[0], Pose(mask=0))

    def test_manual_override_requires_new_start_and_new_voice(self):
        motion, link = self.motion()
        motion.tick(1)
        motion.request_follow()
        link.control.return_value = Reply(0, 0, 0, 0)
        motion.tick(1.05)
        self.assertFalse(motion.enabled)
        self.assertFalse(motion.following)
        self.assertFalse(motion.request_follow())
        link.gamepad_request.return_value = GamepadRequest(0, 0, 3, True)
        motion.tick(1.3)
        self.assertTrue(motion.enabled)
        self.assertFalse(motion.following)
        link.stop.assert_not_called()

    def test_ambiguous_request_is_not_replayed(self):
        motion, link = self.motion()
        motion.blocked = True
        motion.tick(1)
        link.accept_request.assert_not_called()
        link.gamepad_request.return_value = GamepadRequest(0, 0, 2, False)
        motion.tick(1.3)
        link.gamepad_request.return_value = GamepadRequest(0, 0, 3, True)
        motion.tick(1.6)
        link.accept_request.assert_called_once_with(3)

    def test_serial_failure_drops_following_and_blocks_replaying_request(self):
        motion, link = self.motion()
        motion.tick(1)
        motion.request_follow()
        motion.log.side_effect = lambda *args, **kwargs: motion.closed.set()
        link.control.side_effect = RuntimeError("ACK lost")
        motion._run()
        self.assertFalse(motion.enabled)
        self.assertFalse(motion.following)
        self.assertTrue(motion.blocked)
        self.assertIsNone(motion.link)
        link.close.assert_called_once()

    def test_halt_then_frames_cannot_resume_motion(self):
        motion, link = self.motion()
        motion.tick(1)
        motion.request_follow()
        motion.halt()
        motion.observe((0, 0.03), 1.1)
        motion.tick(1.1)
        self.assertEqual(link.control.call_args.args[0].left, 0)

    def test_turns_have_correct_polarity_and_close_ball_stops(self):
        config = FollowConfig()
        self.assertEqual(wheel_target(-0.6, 0.05, config), Pose(-35, 35, mask=0))
        self.assertEqual(wheel_target(0.6, 0.05, config), Pose(35, -35, mask=0))
        self.assertEqual(wheel_target(0.6, 0.15, config), Pose(mask=0))
        self.assertEqual(wheel_target(float("nan"), 0.05, config), Pose(mask=0))

    def test_nod_stays_small_and_returns_to_neutral_on_lost_ball(self):
        motion = FollowMotion("test", FollowConfig(), log=Mock())
        motion.enabled = True
        motion.request_follow()
        for index in range(40):
            now = index * 0.05
            motion.observe((0, 0.04), now)
            pose = motion._pose(now)
            self.assertLessEqual(abs(pose.pitch), 4)
            self.assertEqual((pose.left, pose.right), (0, 0))
        motion.observe(None, 2)
        self.assertEqual(motion._pose(2), Pose(mask=1))

    def test_shutdown_does_not_send_stop_after_manual_override(self):
        motion, link = self.motion()
        motion.tick(1)
        link.control.return_value = Reply(0, 0, 0, 0)
        motion.close()
        link.stop.assert_not_called()
        link.close.assert_called_once()

    def test_invalid_parameters_fail_before_moving(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "follow.json"
            for values in ({"forward_speed_mm_s": 150}, {"nod_degrees": 20},
                           {"vision_timeout_seconds": 10}, {"stop_size": 0.01},
                           {"forward_speed_mm_s": True}, {"nod_degrees": 4.5}):
                path.write_text(json.dumps(values), encoding="utf-8")
                with self.assertRaises(ValueError):
                    FollowConfig.load(path)

    def test_no_gamepad_start_acquires_control_but_keeps_wheels_stopped(self):
        motion, link = self.motion()
        link.arm.return_value = Reply(0, 1, 0, 0)
        with patch("dingdong.follow_motion.Thread"):
            motion.start(require_start=False)
        link.arm.assert_called_once()
        link.gamepad_request.assert_not_called()
        self.assertTrue(motion.enabled)
        self.assertFalse(motion.following)
        self.assertIsNone(motion.dance)
        self.assertEqual(link.control.call_args.args[0], Pose(mask=0))

    def test_no_gamepad_refused_arm_releases_serial_and_does_not_spawn_worker(self):
        motion, link = self.motion()
        link.arm.return_value = Reply(3, 0, 0, 0)
        with patch("dingdong.follow_motion.Thread") as worker:
            with self.assertRaises(RuntimeError):
                motion.start(require_start=False)
        worker.assert_not_called()
        link.close.assert_called_once()
        self.assertFalse(motion.enabled)
        self.assertIsNone(motion.link)

    def test_no_gamepad_busy_port_fails_immediately(self):
        motion = FollowMotion("test", FollowConfig(),
                              link_factory=Mock(side_effect=RuntimeError("port busy")))
        with self.assertRaisesRegex(RuntimeError, "port busy"):
            motion.start(require_start=False)
        self.assertIsNone(motion.thread)

    def test_no_gamepad_does_not_automatically_rearm_after_manual_takeover(self):
        motion, link = self.motion()
        link.arm.return_value = Reply(0, 1, 0, 0)
        with patch("dingdong.follow_motion.Thread"):
            motion.start(require_start=False)
        motion.request_follow()
        link.control.return_value = Reply(2, 0, 0, 0)
        motion.tick(100)
        motion.tick(101)
        self.assertFalse(motion.enabled)
        self.assertFalse(motion.request_follow())
        self.assertNotIn("START", motion.describe())
        link.arm.assert_called_once()
        link.gamepad_request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
