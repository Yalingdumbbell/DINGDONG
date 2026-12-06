from pathlib import Path
import signal
import subprocess
import unittest
from unittest.mock import Mock, patch

import run_person


class RunPersonTests(unittest.TestCase):
    def setUp(self):
        # Exercise Linux process-group policy from the Windows test host.
        patcher = patch.object(run_person.signal, "SIGKILL", 9, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_detector_start_failure_stops_monitor_and_keeps_error_code(self):
        detector = Mock(pid=101)
        detector.poll.return_value = 2
        monitor = Mock(pid=102)
        factory = Mock(side_effect=[detector, monitor])
        with patch.object(run_person, "stop_processes") as stop, patch("builtins.print"):
            self.assertEqual(run_person.run(Path("app"), ["fps:=20"], factory=factory), 2)
        stop.assert_called_once_with([detector, monitor])
        self.assertEqual(factory.call_args_list[0].args[0], ["bash", str(Path("app/start_person.sh")), "fps:=20"])
        self.assertEqual(factory.call_args_list[1].args[0], ["bash", str(Path("app/monitor.sh"))])
        self.assertTrue(all(call.kwargs["start_new_session"] for call in factory.call_args_list))

    def test_monitor_failure_stops_detector(self):
        detector, monitor = Mock(pid=101), Mock(pid=102)
        detector.poll.return_value = None
        monitor.poll.return_value = 1
        with patch.object(run_person, "stop_processes") as stop, patch("builtins.print"):
            code = run_person.run(Path("app"), [], factory=Mock(side_effect=[detector, monitor]))
        self.assertEqual(code, 1)
        stop.assert_called_once_with([detector, monitor])

    def test_one_keyboard_interrupt_stops_both_children(self):
        detector, monitor = Mock(pid=101), Mock(pid=102)
        detector.poll.return_value = monitor.poll.return_value = None
        with patch.object(run_person, "stop_processes") as stop, patch("builtins.print"):
            code = run_person.run(Path("app"), [], factory=Mock(side_effect=[detector, monitor]),
                                  pause=Mock(side_effect=KeyboardInterrupt))
        self.assertEqual(code, 130)
        stop.assert_called_once_with([detector, monitor])

    def test_second_process_creation_failure_cleans_up_first(self):
        detector = Mock(pid=101)
        with patch.object(run_person, "stop_processes") as stop, patch("builtins.print"):
            with self.assertRaises(OSError):
                run_person.run(Path("app"), [], factory=Mock(side_effect=[detector, OSError("failed")]))
        stop.assert_called_once_with([detector])

    def test_cleanup_signals_groups_even_after_leader_exit(self):
        process = Mock(pid=101)
        process.poll.return_value = 0
        with patch.object(run_person.os, "killpg", create=True) as kill:
            run_person.stop_processes([process])
        self.assertEqual(kill.call_args_list[0].args, (101, signal.SIGINT))
        self.assertEqual(kill.call_args_list[1].args, (101, signal.SIGTERM))

    def test_unresponsive_children_are_force_stopped(self):
        process = Mock(pid=101)
        process.poll.return_value = None
        process.wait.side_effect = subprocess.TimeoutExpired("test", 0)
        with patch.object(run_person.os, "killpg", create=True) as kill:
            run_person.stop_processes([process])
        self.assertEqual([call.args[1] for call in kill.call_args_list],
                         [signal.SIGINT, signal.SIGTERM, signal.SIGKILL])

    def test_follow_mode_starts_third_child_with_matching_image_size(self):
        detector, monitor, follower = Mock(pid=101), Mock(pid=102), Mock(pid=103)
        detector.poll.return_value = monitor.poll.return_value = None
        follower.poll.return_value = 1
        factory = Mock(side_effect=[detector, monitor, follower])
        with patch.object(run_person, "stop_processes") as stop, patch("builtins.print"):
            code = run_person.run(Path("app"), ["width:=800", "height:=600"], follow=True,
                                  dry_run=True, target_id=3, factory=factory)
        self.assertEqual(code, 1)
        command = factory.call_args_list[2].args[0]
        self.assertIn("--dry-run", command)
        self.assertEqual(command[command.index("--image-width") + 1], "800")
        self.assertEqual(command[command.index("--image-height") + 1], "600")
        self.assertEqual(command[command.index("--target-id") + 1], "3")
        stop.assert_called_once_with([detector, monitor, follower])
