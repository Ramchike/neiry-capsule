"""Local webview interface backed by the existing Neiry controller."""
import argparse
import math
import os
import queue
import sys
import threading
import time
from pathlib import Path

import webview

os.environ.setdefault('MPLBACKEND', 'Agg')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from lesson_2.control import App


class ControllerWorker:
    """Keep SDK updates and all control actions on a single worker thread."""
    def __init__(self, factory=lambda: App(headless=True)):
        self._factory = factory
        self._queue = queue.Queue(maxsize=32)
        self._lock = threading.Lock()
        self._state = {'loading': True, 'message': 'Запускаем приложение'}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name='neiry-controller', daemon=True)

    def start(self):
        self._thread.start()

    def close(self):
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=4)

    def get_state(self):
        with self._lock:
            return self._state.copy()

    def action(self, name, value=None):
        allowed = {'scan', 'select_band', 'select_car', 'connect', 'disconnect', 'calibrate', 'begin_block', 'toggle', 'stop',
                   'set_motor_power'}
        if name not in allowed:
            return {'ok': False, 'error': 'Неизвестная команда'}
        if name == 'set_motor_power' and (type(value) is not int or not 1 <= value <= 100):
            return {'ok': False, 'error': 'Мощность должна быть от 1 до 100 %'}
        if self._stop.is_set() or not self._thread.is_alive():
            return {'ok': False, 'error': 'Контроллер не работает'}
        try:
            self._queue.put_nowait((name, value))
            return {'ok': True}
        except queue.Full:
            return {'ok': False, 'error': 'Приложение занято'}

    def _publish(self, app):
        now = time.monotonic()
        sensors = {}
        for name in ('O1', 'O2', 'T3', 'T4'):
            val, timestamp = app.monitor.resistances.get(name, (None, 0)) if app.monitor else (None, 0)
            contact = None if val is None or now - timestamp >= 3 or val < 0 else (round(val / 1000, 1) if math.isfinite(val) else '∞')
            alpha = app.last_alpha.get(name) if now - app.last_psd < 1 else None
            sensors[name] = {'contact': contact, 'alpha': round(alpha, 2) if alpha is not None and math.isfinite(alpha) else None}
        selected = app.selected_car()
        signal_good = bool(app.connected and app.monitor and app.monitor.contact_ok() and now - app.last_psd < 1)
        model_report = app.model.get('report', {}) if app.model else {}
        state = {'loading': False, 'bands': [{'id': key, 'name': name} for key, name in list(app.bands.items())],
                 'cars': list(app.cars), 'selected_band': app.selected_band(), 'selected_car': selected['id'] if selected else None,
                 'band_connected': app.connected, 'car_status': app.car_status(), 'sync': app.sync,
                 'calibrated': app.calibrated, 'calibration_active': app.calibration is not None,
                 'calibration_block': app.calibration.block + 1 if app.calibration else None,
                 'calibration_running': app.calibration.started is not None if app.calibration else False,
                 'label': app.label if signal_good else None, 'signal_good': signal_good,
                 'command': app.last_command, 'motor_power': app.motor_power, 'sensors': sensors, 'message': app.message,
                 'ready_for_pilot': app.model.get('ready_for_pilot') if app.calibrated and app.model else None,
                 'model_report': {k: model_report.get(k) for k in ('5', '6')}, 'log': str(app.log.name)}
        with self._lock:
            self._state = state

    def _dispatch(self, app, name, value):
        if name == 'select_band':
            if app.device is None and value in app.bands:
                app.band_index = list(app.bands).index(value)
        elif name == 'select_car':
            if not app.car_active():
                app.car_index = next((i for i, car in enumerate(app.cars) if car['id'] == value), -1)
        elif name == 'set_motor_power':
            app.motor_power = value
        else:
            getattr(app, name)(None)

    def _run(self):
        app = None
        try:
            app = self._factory()
            while not self._stop.is_set():
                try:
                    while True:
                        name, value = self._queue.get_nowait()
                        self._dispatch(app, name, value)
                except queue.Empty:
                    pass
                app.tick()
                self._publish(app)
                self._stop.wait(.1)
        except Exception as exc:
            if app is not None:
                try:
                    app.stop(None)
                except Exception:
                    pass
            with self._lock:
                self._state = {'loading': False, 'error': True, 'message': 'Ошибка контроллера: ' + str(exc)}
        finally:
            if app is not None:
                try:
                    app.close(None)
                except Exception:
                    pass


class API:
    def __init__(self, worker):
        self._worker = worker

    def get_state(self):
        return self._worker.get_state()

    def action(self, name, value=None):
        return self._worker.action(name, value)


def main(*, serial=None, car_id=None):
    def create_controller():
        app = App(headless=True, serial=serial, car_id=car_id)
        if serial or car_id:
            app.scan(None)
        return app

    worker = ControllerWorker(create_controller)
    window = webview.create_window('Neiry Car', str(ROOT / 'dashboard' / 'index.html'), js_api=API(worker),
                                   width=1300, height=850, min_size=(640, 500))
    window.events.closed += worker.close
    worker.start()
    try:
        webview.start()
    finally:
        worker.close()


if __name__ == '__main__':
    argparse.ArgumentParser(description='Окно управления Neiry Car').parse_args()
    main()
