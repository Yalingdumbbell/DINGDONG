import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Reply
import unittest
from unittest.mock import Mock

from person_follow import Config, H60Control, PersonFollower, ControlFeedback
from h60_link.core import Pose


class PersonFollowTests(unittest.TestCase):
    def test_straight_trim_reduces_left_without_changing_turns_or_stop(self):
        policy = PersonFollower(Config(stable_frames=4, left_speed_scale=0.9))
        now = self.confirm(policy)
        policy.command(now)
        for index in range(1, 21):
            tick = now + index * 0.05
            policy.observe({3: (260, 0, 120, 470)}, tick, ("straight", index), 0.1)
            pose = policy.command(tick)
        self.assertLess(pose.left, pose.right)
        self.assertAlmostEqual(pose.left / pose.right, 0.9, delta=0.03)
        for index in range(21, 41):
            tick = now + index * 0.05
            policy.observe({3: (440, 0, 120, 470)}, tick, ("turn", index), 0.1)
            pose = policy.command(tick)
        self.assertEqual((pose.left, pose.right), (30, -30))
        policy.observe({}, tick + 0.03, "lost", 0.1)
        self.assertEqual(policy.command(tick + 0.04), Pose(mask=0))

    def test_old_configs_keep_equal_default_scales(self):
        config = Config.from_values({"forward_speed_mm_s": 40})
        self.assertEqual((config.left_speed_scale, config.right_speed_scale), (1, 1))

    def test_trim_cannot_increase_wheel_commands_or_reverse_them(self):
        for value in (1.1, 0, -1, float("nan"), True):
            with self.assertRaises(ValueError):
                Config.from_values({"left_speed_scale": value})

    def test_trim_editor_preserves_other_settings_and_backup(self):
        from set_drive_trim import update
        with TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            original = {"turn_speed_mm_s": 35, "stop_width_ratio": 0.4}
            path.write_text(json.dumps(original), encoding="utf-8")
            backup = update(path, 0.9, 1)
            current = json.loads(path.read_text())
            self.assertEqual(current["turn_speed_mm_s"], 35)
            self.assertEqual(current["stop_width_ratio"], 0.4)
            self.assertEqual(current["left_speed_scale"], 0.9)
            self.assertEqual(json.loads(backup.read_text()), original)

    def test_control_feedback_distinguishes_command_from_encoder_reading(self):
        feedback = ControlFeedback()
        self.assertEqual(feedback.describe(10), "")
        feedback.record(Pose(30, 30, mask=0), Reply(status=0, mode=1, left=0, right=0), 10)
        feedback.record(Pose(30, 30, mask=0), Reply(status=0, mode=1, left=12, right=14), 10.1)
        text = feedback.describe(10.2)
        self.assertIn("status=0 mode=1", text)
        self.assertIn("左 12，右 14", text)
        self.assertIn("0.20 秒", text)

    def test_control_feedback_resets_duration_on_stop_and_message_gap(self):
        feedback = ControlFeedback()
        reply = Reply(status=0, mode=1, left=0, right=0)
        feedback.record(Pose(30, 30, mask=0), reply, 10)
        feedback.record(Pose(mask=0), reply, 10.1)
        self.assertIn("0.00 秒", feedback.describe(10.1))
        feedback.record(Pose(30, 30, mask=0), reply, 10.2)
        feedback.record(Pose(30, 30, mask=0), reply, 10.6)
        self.assertIn("0.00 秒", feedback.describe(10.6))

    def policy(self, target_id=None):
        return PersonFollower(Config(stable_frames=4), target_id=target_id)

    def confirm(self, policy, box=(260, 0, 120, 470), track=3, now=10, age=0.22):
        for index in range(4):
            policy.observe({track: box}, now + index * 0.03, (now, index), age)
        return now + 0.09

    def test_no_messages_keep_wheels_stopped(self):
        self.assertEqual(self.policy().command(10), Pose(mask=0))

    def test_unique_stable_target_is_required_before_motion(self):
        policy = self.policy()
        for index in range(3):
            policy.observe({3: (260, 0, 120, 470)}, 10 + index * 0.03, index, 0.22)
            self.assertEqual(policy.command(10 + index * 0.03), Pose(mask=0))
        policy.observe({3: (260, 0, 120, 470)}, 10.09, 3, 0.22)
        pose = policy.command(10.10)
        self.assertEqual(policy.locked_id, 3)
        self.assertGreater(pose.left, 0)
        self.assertEqual(pose.left, pose.right)

    def test_multiple_people_do_not_pick_initial_target(self):
        policy = self.policy()
        for index in range(6):
            policy.observe({3: (260, 0, 120, 470), 4: (20, 0, 120, 470)}, 10 + index * 0.03, index, 0.22)
        self.assertIsNone(policy.locked_id)
        self.assertEqual(policy.command(10.16), Pose(mask=0))

    def test_locked_target_survives_other_people_entering(self):
        policy = self.policy()
        now = self.confirm(policy)
        policy.observe({3: (260, 0, 120, 470), 4: (20, 0, 120, 470)}, now + 0.03, "new", 0.22)
        policy.command(now + 0.03)
        self.assertGreater(policy.command(now + 0.08).left, 0)
        self.assertEqual(policy.locked_id, 3)

    def test_lost_person_does_not_switch_to_bystander(self):
        policy = self.policy()
        now = self.confirm(policy)
        policy.command(now)
        policy.observe({9: (260, 0, 120, 470)}, now + 0.03, "new", 0.22)
        self.assertEqual(policy.command(now + 0.04), Pose(mask=0))
        self.assertEqual(policy.locked_id, 3)
        self.assertIn("不切换", policy.status)

    def test_requested_id_is_respected(self):
        policy = self.policy(target_id=9)
        self.confirm(policy, track=3)
        self.assertEqual(policy.command(10.1), Pose(mask=0))
        self.assertEqual(policy.locked_id, 9)

    def test_repeated_frame_does_not_confirm_or_refresh_target(self):
        policy = self.policy()
        policy.observe({3: (260, 0, 120, 470)}, 10, "same", 0.22)
        for index in range(10):
            policy.observe({3: (260, 0, 120, 470)}, 10.03 + index * 0.03, "same", 0.22)
        self.assertEqual(policy.matches, 1)
        self.assertEqual(policy.received, 10)
        self.assertEqual(policy.command(10.4), Pose(mask=0))

    def test_old_frame_future_frame_and_invalid_time_cannot_drive(self):
        for age in (0.5, -0.2, float("nan"), float("inf")):
            policy = self.policy()
            self.confirm(policy, age=age)
            self.assertEqual(policy.command(10.1), Pose(mask=0))

    def test_arriving_old_frames_keep_precise_rejection_instead_of_timeout(self):
        policy = self.policy()
        for index in range(30):
            now = 10 + index / 30
            policy.observe({3: (260, 0, 120, 470)}, now, index, 0.63)
            self.assertEqual(policy.command(now + 0.01), Pose(mask=0))
            self.assertIn("630ms", policy.status)
            self.assertNotIn("检测消息超时", policy.status)
        self.assertEqual(policy.command(11.5), Pose(mask=0))
        self.assertIn("检测消息超时", policy.status)

    def test_corrected_camera_timestamps_restore_confirmation_without_relaxing_limits(self):
        policy = self.policy()
        self.confirm(policy, age=0.63)
        self.assertEqual(policy.command(10.1), Pose(mask=0))
        now = self.confirm(policy, now=11, age=0.03)
        policy.command(now)
        self.assertGreater(policy.command(now + 0.05).left, 0)
        self.assertEqual(policy.config.max_frame_age_seconds, 0.35)
        self.assertEqual(policy.config.message_timeout_seconds, 0.25)
        self.assertEqual(policy.command(now + 0.26), Pose(mask=0))

    def test_normal_bpu_delay_is_accepted_but_not_extended_forever(self):
        policy = self.policy()
        now = self.confirm(policy, age=0.22)
        policy.command(now)
        self.assertGreater(policy.command(now + 0.05).left, 0)
        self.assertEqual(policy.command(now + 0.14), Pose(mask=0))
        self.assertIn("过旧", policy.status)

    def test_message_timeout_stops_immediately_without_ramp_down(self):
        policy = self.policy()
        now = self.confirm(policy, age=0.01)
        policy.command(now)
        self.assertGreater(policy.command(now + 0.05).left, 0)
        self.assertEqual(policy.command(now + 0.26), Pose(mask=0))

    def test_near_body_stops_and_hysteresis_prevents_chatter(self):
        policy = self.policy()
        now = self.confirm(policy, box=(230, 0, 240, 479))
        self.assertEqual(policy.command(now), Pose(mask=0))
        policy.observe({3: (220, 0, 205, 479)}, now + 0.03, "middle", 0.22)
        self.assertEqual(policy.command(now + 0.03), Pose(mask=0))
        policy.observe({3: (230, 0, 180, 479)}, now + 0.06, "far", 0.22)
        self.assertGreater(policy.command(now + 0.06).left, 0)

    def test_left_and_right_turns_match_existing_wheel_convention(self):
        for box, sign in (((80, 0, 120, 470), -1), ((440, 0, 120, 470), 1)):
            policy = self.policy()
            now = self.confirm(policy, box=box)
            policy.command(now)
            pose = policy.command(now + 0.05)
            self.assertGreater(pose.left * sign, 0)
            self.assertLess(pose.right * sign, 0)

    def test_speed_and_acceleration_are_bounded_and_servo_is_not_requested(self):
        policy = self.policy()
        now = self.confirm(policy)
        previous = policy.command(now)
        for index in range(1, 101):
            tick = now + index * 0.05
            policy.observe({3: (260, 0, 120, 470)}, tick, index + 10, 0.22)
            pose = policy.command(tick)
            self.assertLessEqual(abs(pose.left), 40)
            self.assertLessEqual(abs(pose.right), 40)
            self.assertLessEqual(abs(pose.left - previous.left), 5)
            self.assertEqual((pose.pitch, pose.yaw, pose.mask), (0, 0, 0))
            previous = pose

    def test_reappearing_target_needs_new_stable_frames(self):
        policy = self.policy()
        now = self.confirm(policy)
        policy.observe({}, now + 0.03, "missing", 0.22)
        for index in range(3):
            tick = now + 0.06 + index * 0.03
            policy.observe({3: (260, 0, 120, 470)}, tick, ("back", index), 0.22)
            self.assertEqual(policy.command(tick), Pose(mask=0))

    def test_initial_confirmation_resets_after_message_gap(self):
        policy = self.policy()
        policy.observe({3: (260, 0, 120, 470)}, 10, 0, 0.22)
        policy.observe({3: (260, 0, 120, 470)}, 10.4, 1, 0.22)
        self.assertEqual(policy.matches, 1)

    def test_invalid_tuning_is_rejected(self):
        example = Path(__file__).resolve().parents[1] / "person_follow_config.example.json"
        for name, value in (("forward_speed_mm_s", 121), ("turn_speed_mm_s", 100),
                            ("stable_frames", True), ("message_timeout_seconds", 1),
                            ("max_frame_age_seconds", float("nan")), ("steering_sign", 0)):
            with TemporaryDirectory() as directory:
                config = json.loads(example.read_text())
                config[name] = value
                path = Path(directory) / "config.json"
                path.write_text(json.dumps(config))
                with self.assertRaises(ValueError):
                    Config.load(path)

    def test_h60_arm_and_manual_takeover_do_not_auto_rearm_or_send_stop(self):
        link = Mock()
        link.arm.return_value = link.control.return_value = Reply(status=0, mode=1)
        driver = H60Control(link)
        driver.start()
        self.assertEqual(link.control.call_args.args[0], Pose(mask=0))
        link.control.return_value = Reply(status=2, mode=0)
        with self.assertRaises(RuntimeError):
            driver.tick(Pose(20, 20, mask=0))
        with self.assertRaises(RuntimeError):
            driver.tick(Pose(20, 20, mask=0))
        driver.close()
        link.arm.assert_called_once()
        link.stop.assert_not_called()
        link.close.assert_called_once()

    def test_h60_communication_failure_propagates_and_cleanup_attempts_zero(self):
        link = Mock()
        link.arm.return_value = link.control.return_value = Reply(status=0, mode=1)
        driver = H60Control(link)
        driver.start()
        link.control.side_effect = RuntimeError("ACK timeout")
        with self.assertRaises(RuntimeError):
            driver.tick(Pose(20, 20, mask=0))
        driver.close()
        self.assertEqual(link.control.call_args.args[0], Pose(mask=0))
        link.close.assert_called_once()

    def test_h60_declined_control_does_not_drive(self):
        link = Mock()
        link.arm.return_value = Reply(status=2, mode=0)
        driver = H60Control(link)
        with self.assertRaises(RuntimeError):
            driver.start()
        driver.close()
        link.control.assert_not_called()
