import ctypes
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from lesson_2 import control


class ConnectionTest(unittest.TestCase):
    def test_device_with_failed_construction_does_not_release_null_pointer(self):
        device = control.BandDevice.__new__(control.BandDevice)
        device._pointer = ctypes.POINTER(ctypes.c_int)()
        device._lib = Mock()
        device.release()
        device._lib.clCDevice_Release.assert_not_called()

    def test_connects_headband_without_car_and_keeps_calibration_when_car_is_added(self):
        with (
            TemporaryDirectory() as root,
            patch.object(control, 'ROOT', Path(root)),
            patch.object(control, 'Capsule'),
            patch.object(control, 'DeviceLocator'),
            patch.object(control, 'BandDevice') as device,
            patch.object(control.subprocess, 'Popen') as launch_car,
        ):
            app = control.App(headless=True)
            self.addCleanup(app.log.close)
            app.bands = {'band-1': 'Headband'}
            app.band_index = 0

            app.connect(None)

            device.return_value.connect.assert_called_once_with(False)
            launch_car.assert_not_called()
            app.connected = True
            model = {'channels': ['O1', 'T3', 'T4', 'O2']}
            app.model = model
            app.calibrated = True
            app.toggle(None)
            self.assertFalse(app.sync)

            app.cars = [{'name': 'neuro_car_test', 'id': 'car-id'}]
            app.car_index = 0
            app.connect(None)
            self.addCleanup(app.car_dir.cleanup)

            device.return_value.connect.assert_called_once_with(False)
            launch_car.assert_called_once_with(
                ['swift', str(Path(root) / 'tools' / 'car_drive.swift'), 'car-id', app.car_dir.name]
            )
            self.assertTrue(app.calibrated)
            self.assertIs(app.model, model)
            self.assertFalse(app.sync)
