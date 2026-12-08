"""Desktop connection and EEG-to-car control for the Neiry course."""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

import matplotlib.pyplot as plt
from matplotlib.widgets import Button

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from CapsuleSDK.Capsule import Capsule, Capsule_Log_Level
from CapsuleSDK.Device import Device
from CapsuleSDK.DeviceLocator import DeviceLocator
from CapsuleSDK.DeviceType import DeviceType
from lesson_2.model import features, predict
from lesson_2.session import ContactMonitor


class Decision:
    def __init__(self):
        self.driving = False
        self.since = None
        self.target = None

    def update(self, label, good, now):
        if not good or label not in (0, 1):
            self.driving = False
            self.target = self.since = None
            return 'S'
        target = label == 1
        if target == self.driving:
            self.target = self.since = None
        elif self.target != target:
            self.target, self.since = target, now
        elif now - self.since >= (1.0 if target else 0.3):
            self.driving = target
            self.target = self.since = None
        return 'F,100' if self.driving else 'S'


class App:
    def __init__(self):
        self.cap = Capsule(str(ROOT / 'CapsuleSDK/libCapsuleClient.dylib'))
        self.cap.set_log_level(Capsule_Log_Level.Error)
        self.loc = DeviceLocator(self.cap.get_lib())
        self.loc.set_on_devices_list(self.on_devices)
        self.bands = {}
        self.cars = []
        self.band_index = self.car_index = 0
        self.device = None
        self.connected = False
        self.started = False
        self.monitor = None
        self.label = None
        self.last_psd = 0
        self.last_timestamp = None
        self.sync = False
        self.last_command = 'S'
        self.last_label = None
        self.decision = Decision()
        self.car = None
        self.car_dir = None
        self.scan_process = None
        self.car_lock = threading.Lock()
        self.message = 'Найдите устройства и выберите нужные'
        paths = sorted(ROOT.glob('recordings/*/model-occipital.json'), key=lambda p: p.stat().st_mtime, reverse=True)
        self.model = json.loads(paths[0].read_text()) if paths else None
        self.log = (ROOT / 'logs' / time.strftime('%Y%m%d-%H%M%S-control.log')).open('a', buffering=1)
        os.chmod(self.log.name, 0o600)
        self.figure = plt.figure(figsize=(9, 6), facecolor='#f6f7f8')
        self.figure.canvas.manager.set_window_title('Neiry Car')
        self.figure.text(.06, .91, 'Neiry Car', fontsize=24, weight='bold', color='#19242c')
        self.info = self.figure.text(.06, .78, '', fontsize=13, va='top', linespacing=2.0, color='#24333c')
        self.state = self.figure.text(.06, .33, '', fontsize=13, va='top', linespacing=1.6, color='#24333c')
        self.buttons = []
        self.button(.06, .61, .19, 'Найти', self.scan)
        self.button(.27, .61, .20, 'Повязка ›', self.next_band)
        self.button(.49, .61, .20, 'Машинка ›', self.next_car)
        self.button(.71, .61, .22, 'Подключить', self.connect)
        self.sync_button = self.button(.06, .11, .38, 'Включить синхронизацию', self.toggle)
        self.button(.48, .11, .22, 'Стоп', self.stop)
        self.figure.canvas.mpl_connect('close_event', self.close)
        self.timer = self.figure.canvas.new_timer(interval=100)
        self.timer.add_callback(self.tick)
        self.timer.start()
        self.paint()

    def log_event(self, message):
        print(message, flush=True)
        self.log.write(time.strftime('%Y-%m-%d %H:%M:%S ') + message + '\n')

    def button(self, x, y, w, label, callback):
        ax = self.figure.add_axes([x, y, w, .075])
        button = Button(ax, label, color='#e5ebee', hovercolor='#d2e0e5')
        button.label.set_fontsize(10)
        button.on_clicked(callback)
        self.buttons.append(button)
        return button

    def scan(self, _):
        if self.device is None:
            self.bands.clear()
            self.loc.request_devices(DeviceType.Any, 15)
        if self.scan_process is None or self.scan_process.poll() is not None:
            with self.car_lock:
                self.cars.clear()
            self.scan_process = subprocess.Popen(['swift', str(ROOT / 'tools/scan_cars.swift')], stdout=subprocess.PIPE, text=True)
            threading.Thread(target=self.read_cars, daemon=True).start()
        self.message = 'Ищем устройства'
        self.log_event(self.message)

    def read_cars(self):
        for line in self.scan_process.stdout:
            name = line.strip()
            if name.startswith('neuro_car_'):
                with self.car_lock:
                    if name not in self.cars:
                        self.cars.append(name)

    def on_devices(self, locator, devices, reason):
        try:
            for i in range(len(devices)):
                info = devices[i]
                if info.get_type() == DeviceType.Band:
                    self.bands[info.get_serial()] = info.get_name()
        except (ValueError, RuntimeError) as exc:
            self.log_event('Ошибка поиска: ' + str(exc))

    def next_band(self, _):
        if self.bands and self.device is None:
            self.band_index = (self.band_index + 1) % len(self.bands)
            self.paint()

    def next_car(self, _):
        if self.cars and self.car is None:
            self.car_index = (self.car_index + 1) % len(self.cars)
            self.paint()

    def selected_band(self):
        values = list(self.bands)
        return values[self.band_index % len(values)] if values else None

    def selected_car(self):
        with self.car_lock:
            return self.cars[self.car_index % len(self.cars)] if self.cars else None

    def connect(self, _):
        serial, name = self.selected_band(), self.selected_car()
        if self.model is None:
            self.message = 'Модель не найдена в recordings'
            return
        if not serial or not name:
            self.message = 'Выберите повязку и машинку'
            return
        if self.car is not None and self.car.poll() is not None:
            self.car = None
            if self.car_dir:
                self.car_dir.cleanup()
                self.car_dir = None
        if self.device is None:
            self.device = Device(self.loc, serial, self.cap.get_lib())
            self.device.set_on_connection_status_changed(self.on_connection)
            self.device.set_on_resistances(self.on_resistances)
            self.device.set_on_eeg(self.on_eeg)
            self.device.set_on_psd(self.on_psd)
            self.device.connect(False)
        if self.car is None:
            self.car_dir = tempfile.TemporaryDirectory(prefix='neiry-control-')
            self.car = subprocess.Popen(['swift', str(ROOT / 'tools/car_drive.swift'), name, self.car_dir.name])
        self.message = 'Подключаем устройства'
        self.log_event(self.message + ' ' + serial + ' ' + name)

    def on_connection(self, device, state):
        self.connected = getattr(state, 'value', state) == 1
        if self.connected:
            names = device.get_channel_names()
            self.channels = [names.get_name_by_index(i) for i in range(len(names))]
            if self.channels != self.model.get('channels'):
                self.message = 'Каналы повязки не совпадают с моделью'
                self.connected = False
                return
            self.monitor = ContactMonitor(self.channels, device.get_eeg_sample_rate(), 'band')
            self.message = 'Повязка подключена'
        else:
            self.sync = False
            self.started = False
            self.message = 'Связь с повязкой потеряна'
        self.log_event(self.message)

    def on_resistances(self, device, packet):
        if self.monitor:
            list(self.monitor.update_resistances(packet))

    def on_eeg(self, device, packet):
        if self.monitor:
            for i in range(packet.get_samples_count()):
                self.monitor.update_eeg(packet, i, packet.get_channels_count())

    def on_psd(self, device, packet):
        timestamp = packet.get_timestamp()
        now = time.monotonic()
        if not math.isfinite(timestamp) or (self.last_timestamp is not None and timestamp <= self.last_timestamp):
            self.label = None
            self.last_psd = 0
            return
        self.last_timestamp = timestamp
        frequencies = [packet.get_frequency(i) for i in range(packet.get_frequencies_count())]
        spectra = [[packet.get_psd(c, i) for i in range(len(frequencies))] for c in range(packet.get_channels_count())]
        try:
            self.label = predict(self.model, features(frequencies, spectra))
            self.last_psd = now
        except (ValueError, KeyError, TypeError):
            self.label = None
            self.last_psd = 0

    def car_status(self):
        if self.car is None:
            return 'не подключена'
        if self.car.poll() is not None:
            return 'связь потеряна'
        path = Path(self.car_dir.name) / 'status'
        return path.read_text().strip() if path.exists() else 'подключаем'

    def toggle(self, _):
        if self.sync:
            self.stop(None)
        elif self.connected and self.car_status() in ('ready', 'stop_written'):
            self.sync = True
            self.message = 'Синхронизация включена'
            self.log_event(self.message)
        else:
            self.message = 'Подключите повязку и машинку'

    def stop(self, _):
        self.sync = False
        self.decision.update(None, False, time.monotonic())
        self.write_command('S')
        self.message = 'Синхронизация выключена'
        self.log_event(self.message)

    def write_command(self, command):
        if self.car_dir:
            path = Path(self.car_dir.name) / 'command'
            temporary = path.with_suffix('.tmp')
            temporary.write_text(command)
            temporary.replace(path)

    def tick(self):
        self.loc.update()
        if self.connected and not self.started:
            self.device.start()
            self.started = True
        now = time.monotonic()
        if self.sync and self.car is not None and self.car.poll() is not None:
            self.sync = False
            self.message = 'Машинка отключилась. Подключите ее снова.'
            self.log_event(self.message)
        good = bool(self.connected and self.monitor and self.monitor.contact_ok() and now - self.last_psd < 1 and self.car_status() in ('ready', 'stop_written', 'forward_written'))
        command = self.decision.update(self.label, self.sync and good, now)
        label = self.label if good else None
        if label != self.last_label:
            self.log_event('Состояние ' + {0: 'глаза открыты', 1: 'глаза закрыты'}.get(label, 'неизвестно'))
            self.last_label = label
        if command != self.last_command:
            self.log_event('Команда ' + command)
            self.last_command = command
        self.write_command(command)
        if self.sync and not good:
            self.message = 'Ожидаем свежий сигнал и связь'
        self.paint()

    def paint(self):
        band = self.selected_band() or 'не найдена'
        car = self.selected_car() or 'не найдена'
        band_state = 'подключена' if self.connected else 'не подключена'
        status = {'ready': 'подключена', 'stop_written': 'стоп отправлен',
                  'forward_written': 'команда вперед отправлена'}.get(self.car_status(), self.car_status())
        self.info.set_text(f'Повязка   {band}   {band_state}\nМашинка   {car}   {status}')
        label = {0: 'глаза открыты', 1: 'глаза закрыты'}.get(self.label, 'ожидаем сигнал') if time.monotonic() - self.last_psd < 1 else 'ожидаем сигнал'
        self.sync_button.label.set_text('Выключить синхронизацию' if self.sync else 'Включить синхронизацию')
        self.state.set_text(f'{label}\n{self.message}')
        self.figure.canvas.draw_idle()

    def close(self, _):
        self.stop(None)
        if self.car is not None:
            time.sleep(.5)
            self.car.terminate()
            try:
                self.car.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.car.kill()
        if self.device is not None:
            try:
                if self.connected:
                    self.device.stop()
                    self.device.disconnect()
            finally:
                self.device.release()
        if self.car_dir:
            self.car_dir.cleanup()
        self.log.close()


def main():
    if sys.platform != 'darwin':
        raise SystemExit('Для запуска нужен macOS и CapsuleSDK')
    app = App()
    plt.show()
    return app


if __name__ == '__main__':
    main()
