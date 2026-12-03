from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lesson_2.live import LiveSession, PulseGate


class PulseGateTest(unittest.TestCase):
    def test_requires_open_hold_and_fires_only_once(self):
        gate = PulseGate()
        self.assertFalse(gate.update(1, 0))
        self.assertFalse(gate.arm(10))
        gate.update(0, 10)
        self.assertFalse(gate.arm(10.9))
        self.assertTrue(gate.arm(11))
        self.assertFalse(gate.update(1, 11.5))
        self.assertFalse(gate.update(0, 12))
        self.assertFalse(gate.update(1, 12.5))
        self.assertFalse(gate.update(1, 13))
        self.assertTrue(gate.update(1, 13.5))
        self.assertFalse(gate.update(1, 15))

    def test_missing_signal_and_timeout_disarm(self):
        for label, now in [(None, 2), (1, 21)]:
            with self.subTest(label=label, now=now):
                gate = PulseGate()
                gate.update(0, 0)
                self.assertTrue(gate.arm(1))
                self.assertFalse(gate.update(label, now))
                self.assertIsNone(gate.deadline)
                self.assertFalse(gate.update(1, now + 2))


class LiveSessionTest(unittest.TestCase):
    def test_preview_starts_without_files_or_cart(self):
        live = LiveSession("noise", None, None)
        live.configure(["noise"], 250)
        live.key_pressed(SimpleNamespace(key="2"))
        self.assertIsNone(live.bench)
        self.assertIsNone(live.recording)
        self.assertIsNone(live.psd_received)

    def test_duplicate_packet_disarms(self):
        live = LiveSession("noise", None, None)
        live.configure(["noise"], 250)
        with patch("lesson_2.live.time.monotonic", return_value=2):
            live.record_psd(100, [], [], 0, None)
            live.gate.update(0, 0)
            self.assertTrue(live.gate.arm(1))
            live.record_psd(100, [], [], 0, None)
        self.assertIsNone(live.gate.deadline)
        self.assertIsNone(live.psd_received)

    def test_psd_gap_disarms_even_if_ui_did_not_tick(self):
        live = LiveSession("noise", None, None)
        live.configure(["noise"], 250)
        with patch("lesson_2.live.time.monotonic", side_effect=[2, 4]):
            live.record_psd(100, [], [], 0, None)
            live.gate.update(0, 0)
            self.assertTrue(live.gate.arm(1))
            live.record_psd(2100, [], [], 0, None)
        self.assertIsNone(live.gate.deadline)


if __name__ == "__main__":
    unittest.main()
