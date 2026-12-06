from types import SimpleNamespace
import unittest

from encoder_check import (VERSION, COUNTERS, PINS, TARGETS, PWM, TICK,
                           Snapshot, describe, signed_delta, verify, read_snapshot)


class ReadOnlyLink:
    def __init__(self, status=0, mode=0):
        self.commands = []
        self.status, self.mode = status, mode
        self.data = {VERSION: (0x4447, 1), COUNTERS: (-1, -32768),
                     PINS: (5, 0x3FF), TARGETS: (0, 0), PWM: (0, 0),
                     TICK: (-1, 1)}

    def request(self, command):
        self.commands.append(command)
        left, right = self.data[command]
        return SimpleNamespace(status=self.status, mode=self.mode, left=left, right=right)


class EncoderCheckTests(unittest.TestCase):
    def test_only_read_commands_and_unsigned_fields(self):
        link = ReadOnlyLink()
        verify(link)
        data = read_snapshot(link)
        self.assertEqual(link.commands, [VERSION, COUNTERS, PINS, TARGETS, PWM, TICK])
        self.assertEqual(data, Snapshot(65535, 32768, 5, 0x3FF, 131071))

    def test_old_firmware_and_bad_signature_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "刷入"):
            verify(ReadOnlyLink(status=1))
        link = ReadOnlyLink()
        link.data[VERSION] = (0, 0)
        with self.assertRaisesRegex(RuntimeError, "标识"):
            verify(link)

    def test_active_host_control_is_not_interrupted_or_rearmed(self):
        link = ReadOnlyLink(mode=1)
        with self.assertRaisesRegex(RuntimeError, "退出跟随"):
            verify(link)
        self.assertEqual(link.commands, [VERSION])

    def test_nonzero_target_or_pwm_rejected(self):
        for command in (TARGETS, PWM):
            link = ReadOnlyLink()
            link.data[command] = (60, 0)
            with self.assertRaisesRegex(RuntimeError, "非零"):
                read_snapshot(link)

    def test_wrap_in_both_directions(self):
        self.assertEqual(signed_delta(1, 65534), 3)
        self.assertEqual(signed_delta(65534, 1), -3)
        self.assertEqual(signed_delta(32768, 32767), 1)

    def test_display_separates_gpio_timer_and_tick(self):
        previous = Snapshot(65535, 5, 0, 0x3FF, 0xFFFFFFCE)
        current = Snapshot(2, 2, 9, 0x3FF, 50)
        text = describe(current, previous)
        self.assertIn("+3", text)
        self.assertIn("-3", text)
        self.assertIn("左10 右01", text)
        self.assertIn("100ms", text)
        self.assertIn("配置正常", text)
        current.flags = 0
        self.assertIn("配置异常 0x000", describe(current, previous))
