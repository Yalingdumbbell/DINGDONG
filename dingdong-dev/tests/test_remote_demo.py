"""Manual driving is untouched until an explicit voice dance request."""
import unittest
from unittest.mock import Mock, patch

from dingdong.core import Pose
from dingdong.follow_motion import FollowConfig, FollowMotion
from dingdong.transport import Reply


class RemoteDemoTests(unittest.TestCase):
    def motion(self):
        link = Mock()
        link.arm.return_value = Reply(0, 1, 0, 0)
        link.control.return_value = Reply(0, 1, 0, 0)
        link.stop.return_value = Reply(0, 0, 0, 0)
        factory = Mock(return_value=link)
        motion = FollowMotion("test", FollowConfig(), link_factory=factory,
                              log=Mock(), remote_demo=True)
        return motion, link, factory

    def plan(self):
        plan = Mock(duration=1)
        plan.sample.side_effect = lambda elapsed: ((Pose(20, -20, mask=3), "跳舞")
                                                 if elapsed < 1 else (None, "结束"))
        return plan

    def start_dance(self, motion):
        motion.request_dance(self.plan())
        motion.heartbeat(100)
        motion.tick(100)

    def test_start_and_interaction_never_touch_manual_control(self):
        motion, link, factory = self.motion()
        with patch("dingdong.follow_motion.Thread"):
            motion.start(require_start=False)
        for now in (1, 2, 3):
            motion.halt()  # Recognition and ordinary questions use this path.
            motion.heartbeat(now)
            motion.tick(now)
        self.assertFalse(motion.request_follow())
        self.assertEqual(motion.expression_event(3), "idle")
        motion.close()
        factory.assert_not_called()
        self.assertEqual(link.mock_calls, [])

    def test_voice_dance_acquires_once_and_completion_returns_manual(self):
        motion, link, _ = self.motion()
        self.start_dance(motion)
        self.assertTrue(motion.is_dancing())
        self.assertEqual(link.control.call_args.args[0], Pose(20, -20, mask=3))
        motion.heartbeat(101)
        motion.tick(101)
        self.assertFalse(motion.is_dancing())
        self.assertFalse(motion.enabled)
        self.assertEqual(motion.dance_outcome(), "completed")
        self.assertEqual(link.control.call_args.args[0], Pose(mask=3))
        calls = list(link.mock_calls)
        motion.tick(102)
        self.assertEqual(link.mock_calls, calls)
        link.arm.assert_called_once()
        link.stop.assert_called_once()
        link.gamepad_request.assert_not_called()

    def test_stop_before_worker_consumes_request_cannot_start_dance(self):
        motion, link, factory = self.motion()
        motion.request_dance(self.plan())
        motion.halt()
        motion.tick(100)
        factory.assert_not_called()
        self.assertFalse(motion.is_dancing())

    def test_manual_takeover_does_not_stop_or_reacquire_manual_driving(self):
        motion, link, _ = self.motion()
        self.start_dance(motion)
        link.control.return_value = Reply(2, 0, 0, 0)
        motion.tick(100.05)
        motion.tick(100.1)
        self.assertFalse(motion.is_dancing())
        link.stop.assert_not_called()
        link.arm.assert_called_once()
        link.control.return_value = Reply(0, 1, 0, 0)
        self.start_dance(motion)
        self.assertEqual(link.arm.call_count, 2)

    def test_busy_gamepad_refuses_dance_without_automatic_retry(self):
        motion, link, _ = self.motion()
        link.arm.return_value = Reply(3, 0, 0, 0)
        self.start_dance(motion)
        motion.tick(100.1)
        self.assertFalse(motion.is_dancing())
        link.arm.assert_called_once()
        link.control.assert_not_called()
        link.stop.assert_not_called()

    def test_takeover_on_last_dance_tick_cannot_report_success(self):
        motion, link, _ = self.motion()
        self.start_dance(motion)
        link.control.return_value = Reply(2, 0, 0, 0)
        motion.heartbeat(101)
        motion.tick(101)
        self.assertEqual(motion.dance_outcome(), "cancelled")
        link.stop.assert_not_called()

    def test_stop_and_heartbeat_timeout_release_dance_control(self):
        for halt in (False, True):
            with self.subTest(halt=halt):
                motion, link, _ = self.motion()
                self.start_dance(motion)
                if halt:
                    motion.halt()
                motion.tick(100.5)
                self.assertFalse(motion.is_dancing())
                self.assertFalse(motion.enabled)
                link.stop.assert_called_once()

    def test_duplicate_queued_voice_request_keeps_original_plan(self):
        motion, _, _ = self.motion()
        plan = self.plan()
        motion.request_dance(plan)
        motion.request_dance(self.plan())
        motion.heartbeat(100)
        motion.tick(100)
        self.assertIs(motion.dance[0], plan)


if __name__ == "__main__":
    unittest.main()
