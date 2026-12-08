import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lesson_2.calibration import Calibration
from lesson_2.control import App, Decision


class Monitor:
    def contact_ok(self):
        return True


class Locator:
    def update(self):
        pass


class Packet:
    def __init__(self, timestamp, closed):
        self.timestamp = timestamp
        self.closed = closed

    def get_timestamp(self):
        return self.timestamp

    def get_frequencies_count(self):
        return 6

    def get_frequency(self, i):
        return 8 + i

    def get_channels_count(self):
        return 4

    def get_psd(self, channel, frequency):
        return 2.0 if self.closed and channel in (0, 3) else 1.0


class ControlCalibrationTest(unittest.TestCase):
    def test_disconnect_clears_partial_calibration_and_timestamp(self):
        app = App.__new__(App)
        app.device = object()
        app.sync = app.started = app.calibrated = True
        app.calibration = Calibration(['O1', 'T3', 'T4', 'O2'])
        app.last_timestamp = 120000
        app.last_psd = 88
        app.label = 1
        app.log_event = lambda message: None
        app.on_connection(None, 0)
        self.assertIsNone(app.calibration)
        self.assertIsNone(app.last_timestamp)
        self.assertEqual(app.last_psd, 0)
        self.assertIsNone(app.label)
        self.assertFalse(app.sync)

    def test_eight_live_blocks_load_model_without_reconnecting(self):
        app = App.__new__(App)
        app.loc = Locator()
        app.device = object()
        app.connected = app.started = True
        app.monitor = Monitor()
        app.channels = ['O1', 'T3', 'T4', 'O2']
        app.bands = {'821733': 'Headband'}
        app.band_index = 0
        app.model = None
        app.label = None
        app.last_psd = 0
        app.last_timestamp = None
        app.last_sensor_log = float('inf')
        app.last_paint = 0
        app.sync = False
        app.car = None
        app.car_dir = None
        app.decision = Decision()
        app.last_label = None
        app.last_command = 'S'
        app.calibrated = False
        app.calibration = Calibration(app.channels, duration=4, settle=1)
        app.message = ''
        app.car_status = lambda: 'не подключена'
        app.log_event = lambda message: None
        app.write_command = lambda command: None
        app.paint = lambda: None
        with tempfile.TemporaryDirectory() as root, patch('lesson_2.control.ROOT', Path(root)):
            for block in range(8):
                start = block * 10
                app.calibration.begin(start)
                for i in range(30):
                    now = start + 1 + i * .1
                    with patch('lesson_2.control.time.monotonic', return_value=now):
                        app.on_psd(None, Packet(now * 1000, block % 2 == 1))
                with patch('lesson_2.control.time.monotonic', return_value=start + 4):
                    app.tick()
        self.assertIsNone(app.calibration)
        self.assertTrue(app.calibrated)
        self.assertEqual(app.model['calibration_blocks'], 8)
        self.assertIsNotNone(app.device)


if __name__ == '__main__':
    unittest.main()
