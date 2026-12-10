import threading
import unittest
from unittest.mock import Mock, patch

from lesson_2.control import App, BAND_SCAN_SECONDS, DeviceLocator, DeviceType


class DeviceDiscoveryTest(unittest.TestCase):
    def setUp(self):
        self.app = App.__new__(App)
        self.app.device = self.app.car = None
        self.app.scan_until = self.app.scan_process = self.app.scan_reader = None
        self.app.loc = Mock()
        self.app.bands = {}
        self.app.cars = []
        self.app.car_lock = threading.Lock()
        self.app.log_event = Mock()

    @patch('lesson_2.control.threading.Thread')
    @patch('lesson_2.control.subprocess.Popen')
    def test_duplicates_do_not_restart_either_scanner(self, launch, reader):
        self.app.scan(None)
        self.app.scan(None)
        self.app.loc.request_devices.assert_called_once_with(DeviceType.Band, BAND_SCAN_SECONDS)
        launch.assert_called_once()
        reader.return_value.start.assert_called_once()

    @patch('lesson_2.control.threading.Thread')
    @patch('lesson_2.control.subprocess.Popen')
    def test_bluetooth_denied_is_reported_without_reading_invalid_sdk_list(self, launch, reader):
        launch.return_value.poll.return_value = 2
        reader.return_value.is_alive.return_value = False
        self.app.scan(None)
        devices = Mock()
        self.app.on_devices(None, devices, Mock(value=DeviceLocator.FailReason.BluetoothDisabled))
        self.app.finish_scan(self.app.scan_until)
        self.assertIn('доступ к Bluetooth', self.app.message)
        self.assertIsNone(self.app.scan_until)
        self.assertEqual(devices.mock_calls, [])
