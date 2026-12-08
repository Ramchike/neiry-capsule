import time
import unittest
from unittest.mock import MagicMock

from lesson_2.dashboard import ControllerWorker


class FakeApp:
    def __init__(self):
        self.bands = {'821733': 'Headband'}
        self.cars = [{'name': 'neuro_car_red', 'id': 'red'}]
        self.band_index = self.car_index = -1
        self.device = self.car = self.monitor = self.model = self.calibration = None
        self.last_alpha = {}
        self.last_psd = 0
        self.last_command = 'S'
        self.connected = self.sync = self.calibrated = False
        self.label = None
        self.message = 'Начало'
        self.log = MagicMock(name='log')
        self.log.name = '/tmp/control.log'
        self.actions = []
        self.closed = False

    def tick(self):
        pass

    def selected_band(self):
        return list(self.bands)[self.band_index] if self.band_index >= 0 else None

    def selected_car(self):
        return self.cars[self.car_index] if self.car_index >= 0 else None

    def car_status(self):
        return 'ready' if self.connected else 'не подключена'

    def connect(self, event):
        self.actions.append(('connect', self.selected_band(), self.selected_car()['id']))
        self.connected = True

    def calibrate(self, event):
        self.actions.append(('calibrate',))
        self.calibrated = True

    def toggle(self, event):
        self.actions.append(('toggle',))
        self.sync = True

    def stop(self, event):
        self.actions.append(('stop',))
        self.sync = False

    def close(self, event):
        self.stop(event)
        self.closed = True


class DashboardTest(unittest.TestCase):
    def test_worker_serializes_actions_and_stops_on_close(self):
        app = FakeApp()
        worker = ControllerWorker(lambda: app)
        worker.start()
        try:
            for action, value in [('select_band', '821733'), ('select_car', 'red'), ('connect', None), ('calibrate', None), ('toggle', None)]:
                self.assertTrue(worker.action(action, value)['ok'])
            deadline = time.monotonic() + 2
            while not worker.get_state().get('sync') and time.monotonic() < deadline:
                time.sleep(.01)
            state = worker.get_state()
            self.assertTrue(state['sync'])
            self.assertTrue(state['calibrated'])
            self.assertEqual(app.actions[:3], [('connect', '821733', 'red'), ('calibrate',), ('toggle',)])
            self.assertFalse(worker.action('arbitrary_code')['ok'])
        finally:
            worker.close()
        self.assertTrue(app.closed)
        self.assertFalse(app.sync)
        self.assertFalse(worker.action('toggle')['ok'])

    def test_signal_label_requires_fresh_contact(self):
        app = FakeApp()
        worker = ControllerWorker(lambda: app)
        app.connected = True
        app.label = 1
        app.last_psd = time.monotonic()
        app.monitor = MagicMock()
        app.monitor.resistances = {}
        app.monitor.contact_ok.return_value = False
        worker._publish(app)
        self.assertIsNone(worker.get_state()['label'])
        app.monitor.contact_ok.return_value = True
        worker._publish(app)
        self.assertEqual(worker.get_state()['label'], 1)
        app.last_psd -= 3
        worker._publish(app)
        self.assertIsNone(worker.get_state()['label'])

    def test_controller_failure_stops_and_publishes_error(self):
        app = FakeApp()
        def fail():
            raise RuntimeError('test failure')
        app.tick = fail
        worker = ControllerWorker(lambda: app)
        worker.start()
        worker._thread.join(timeout=2)
        self.assertTrue(worker.get_state()['error'])
        self.assertEqual(app.actions[-1], ('stop',))
        self.assertTrue(app.closed)


if __name__ == '__main__':
    unittest.main()
