"""Desktop connection and EEG-to-car control for the Neiry course."""
import asyncio
import json
import math
import os
from pathlib import Path
import sys
import threading
import time
import textwrap

import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Ellipse
from matplotlib.widgets import Button

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from CapsuleSDK.Capsule import Capsule, Capsule_Log_Level
from CapsuleSDK.Device import Device, Device_Connection_Status
from CapsuleSDK.DeviceLocator import DeviceLocator
from CapsuleSDK.DeviceType import DeviceType
from CapsuleSDK.Error import CapsuleException
from lesson_2.model import features, predict
from lesson_2.calibration import Calibration
from lesson_2.sdk import capsule_library
from lesson_2.session import ContactMonitor
if sys.platform == 'darwin':
    from lesson_3.swift_car import SwiftCar as CarTransport, scan_cars
else:
    from lesson_3.bluetooth_car import BluetoothCar as CarTransport, scan_cars


BAND_SCAN_SECONDS = 15


class BandDevice(Device):
    def release(self):
        # A failed CapsuleSDK constructor can leave a null ctypes pointer.
        if getattr(self, '_pointer', None):
            super().release()


class Decision:
    def __init__(self):
        self.driving = 'S'
        self.since = None
        self.target = None

    def update(self, label, good, now, power=100):
        if not good or label not in (0, 1):
            self.driving = 'S'
            self.target = self.since = None
            return 'S'
        target = 'B' if label == 1 else 'F'
        if target == self.driving:
            self.target = self.since = None
        elif self.target != target:
            self.target, self.since = target, now
        elif now - self.since >= 0.3:
            self.driving = target
            self.target = self.since = None
        return 'S' if self.driving == 'S' else f'{self.driving},{power}'


class App:
    def __init__(self, *, headless=False, serial=None, car_id=None,
                 scan_for_cars=scan_cars, connect_car=CarTransport):
        self.headless = headless
        self.scan_for_cars = scan_for_cars
        self.connect_car = connect_car
        self.target_serial = serial
        self.target_car_id = car_id
        self.cap = Capsule(str(capsule_library()))
        self.cap.set_log_level(Capsule_Log_Level.Error)
        self.loc = DeviceLocator(self.cap.get_lib())
        self.loc.set_on_devices_list(self.on_devices)
        self.bands = {}
        self.cars = []
        self.band_index = self.car_index = -1
        self.band_page = self.car_page = 0
        self.band_open = self.car_open = False
        self.device = None
        self.connected = False
        self.started = False
        self.monitor = None
        self.label = None
        self.last_psd = 0
        self.last_alpha = {}
        self.last_timestamp = None
        self.sync = False
        self.motor_power = 30
        self.last_command = 'S'
        self.last_car_status = None
        self.last_label = None
        self.last_sensor_log = 0
        self.last_paint = 0
        self.decision = Decision()
        self.car = None
        self.scan_thread = None
        self.scan_stop = threading.Event()
        self.band_scan_until = 0
        self.car_scan_result = None
        self.car_devices = {}
        self.car_error_shown = False
        self.car_lock = threading.Lock()
        self.message = 'Найдите устройства и выберите нужные'
        self.model = None
        self.calibration = None
        self.calibrated = False
        (ROOT / 'logs').mkdir(mode=0o700, exist_ok=True)
        self.log = (ROOT / 'logs' / time.strftime('%Y%m%d-%H%M%S-control.log')).open('a', buffering=1)
        os.chmod(self.log.name, 0o600)
        if self.headless:
            return
        self.figure = plt.figure(figsize=(13, 8), facecolor='#f6f7f8')
        self.figure.canvas.manager.set_window_title('Neiry Car')
        self.figure.text(.05, .93, 'Neiry Car', fontsize=23, weight='bold', color='#19242c')
        self.figure.text(.05, .885, 'Подключение  /  Калибровка  /  Управление', fontsize=10, color='#667782')
        self.figure.text(.05, .815, 'Повязка', fontsize=13, weight='bold', color='#19242c')
        self.figure.text(.34, .815, 'Машинка', fontsize=13, weight='bold', color='#19242c')
        self.figure.text(.70, .815, 'Электроды', fontsize=13, weight='bold', color='#19242c')
        self.info = self.figure.text(.05, .57, '', fontsize=11, va='top', linespacing=1.5, color='#24333c')
        self.figure.text(.70, .785, 'контакт кОм / альфа мкВ²', fontsize=8, color='#667782')
        self.sensors = self.figure.text(.70, .75, '', fontsize=11, va='top', linespacing=2.0, color='#24333c')
        head = self.figure.add_axes([.79, .46, .14, .16])
        self.head = head
        head.set(xlim=(0, 1), ylim=(0, 1), aspect='equal')
        head.axis('off')
        head.add_patch(Ellipse((.5, .5), .7, .85, facecolor='#e5ebee', edgecolor='#aab8bf'))
        head.text(.5, .97, 'FRONT', ha='center', va='top', fontsize=7, color='#667782')
        self.sensor_marks = {}
        for name, position in {'T3': (.21, .58), 'T4': (.79, .58), 'O1': (.37, .22), 'O2': (.63, .22)}.items():
            mark = Circle(position, .065, facecolor='#aab8bf')
            head.add_patch(mark)
            head.text(position[0], position[1], name, ha='center', va='center', fontsize=5, color='white')
            self.sensor_marks[name] = mark
        self.state = self.figure.text(.05, .285, '', fontsize=12, va='top', linespacing=1.15, color='#24333c')
        self.buttons = []
        self.band_selector = self.button(.05, .745, .25, 'Выбрать повязку', lambda event: self.open_list('band'))
        self.car_selector = self.button(.34, .745, .25, 'Выбрать машинку', lambda event: self.open_list('car'))
        self.band_buttons = [self.button(.05, .68 - i * .055, .25, '—', lambda event, n=i: self.choose_band(n)) for i in range(4)]
        self.car_buttons = [self.button(.34, .68 - i * .055, .25, '—', lambda event, n=i: self.choose_car(n)) for i in range(4)]
        self.band_count = self.figure.text(.05, .49, '', fontsize=9, color='#667782')
        self.car_count = self.figure.text(.34, .49, '', fontsize=9, color='#667782')
        self.button(.05, .40, .25, 'Найти', self.scan)
        self.button(.34, .40, .25, 'Подключить', self.connect)
        self.button(.70, .40, .25, 'Отключить', self.disconnect)
        self.button(.05, .33, .25, 'Калибровка', self.calibrate)
        self.button(.34, .33, .25, 'Начать блок', self.begin_block)
        self.sync_button = self.button(.05, .07, .25, 'Синхронизация', self.toggle)
        self.button(.34, .07, .25, 'Стоп', self.stop)
        self.figure.canvas.mpl_connect('close_event', self.close)
        self.figure.canvas.mpl_connect('scroll_event', self.scroll)
        self.figure.canvas.mpl_connect('resize_event', self.resize)
        self.timer = self.figure.canvas.new_timer(interval=100)
        self.timer.add_callback(self.tick)
        self.timer.start()
        self.resize(None)
        self.paint()

    def log_event(self, message):
        print(message, flush=True)
        self.log.write(time.strftime('%Y-%m-%d %H:%M:%S ') + message + '\n')

    def button(self, x, y, w, label, callback):
        ax = self.figure.add_axes([x, y, w, .052])
        button = Button(ax, label, color='#e5ebee', hovercolor='#d2e0e5')
        for spine in ax.spines.values():
            spine.set_visible(False)
        button.label.set_fontsize(10)
        button.on_clicked(callback)
        self.buttons.append(button)
        return button

    def scan(self, _):
        now = time.monotonic()
        if self.device is None and now >= self.band_scan_until:
            self.bands.clear()
            self.band_index, self.band_page = -1, 0
            self.band_scan_until = now + BAND_SCAN_SECONDS
            self.loc.request_devices(DeviceType.Band, BAND_SCAN_SECONDS)
        scanning = self.scan_thread is not None and self.scan_thread.is_alive()
        if not self.car_active() and not scanning:
            with self.car_lock:
                self.cars.clear()
                self.car_devices.clear()
                self.car_index, self.car_page = -1, 0
            self.scan_stop.clear()
            self.car_scan_result = None
            self.scan_thread = threading.Thread(target=self.scan_car_devices, daemon=True)
            self.scan_thread.start()
        self.message = 'Ищем устройства'
        self.log_event(self.message)

    def scan_car_devices(self):
        try:
            asyncio.run(self.scan_for_cars(self.add_car, self.scan_stop))
            self.car_scan_result = f'Машинок найдено: {len(self.cars)}.'
        except Exception as error:
            self.car_scan_result = f'Ошибка поиска Bluetooth: {error}'

    def add_car(self, device_id, name, device):
        with self.car_lock:
            if device_id not in self.car_devices:
                if self.target_car_id and device_id.lower() == self.target_car_id.lower():
                    self.car_index = len(self.cars)
                self.cars.append({'id': device_id, 'name': name})
            self.car_devices[device_id] = device

    def on_devices(self, locator, devices, reason):
        code = getattr(reason, 'value', reason)
        if code != DeviceLocator.FailReason.OK:
            message = 'CapsuleSDK не смог завершить поиск повязки.'
            if code == DeviceLocator.FailReason.BluetoothDisabled:
                message = 'CapsuleSDK не видит Bluetooth. Проверьте, что он включен и приложению разрешен доступ.'
            self.message = message
            self.log_event(message)
            return
        try:
            for i in range(len(devices)):
                info = devices[i]
                if info.get_type() == DeviceType.Band:
                    serial = info.get_serial()
                    self.bands[serial] = info.get_name()
                    if self.device is None and serial == self.target_serial:
                        self.band_index = list(self.bands).index(serial)
            self.log_event(f'Повязок найдено: {len(self.bands)}.')
        except (ValueError, RuntimeError) as exc:
            self.log_event('Ошибка поиска: ' + str(exc))

    def choose_band(self, offset):
        index = self.band_page * 4 + offset
        if self.device is None and index < len(self.bands):
            self.band_index = index
            self.band_open = False

    def choose_car(self, offset):
        index = self.car_page * 4 + offset
        if not self.car_active() and index < len(self.cars):
            self.car_index = index
            self.car_open = False

    def open_list(self, kind):
        attr = kind + '_open'
        setattr(self, attr, not getattr(self, attr))
        setattr(self, ('car' if kind == 'band' else 'band') + '_open', False)

    def page(self, kind, delta):
        values = self.bands if kind == 'band' else self.cars
        attr = kind + '_page'
        setattr(self, attr, max(0, min((max(1, len(values)) - 1) // 4, getattr(self, attr) + delta)))

    def scroll(self, event):
        if self.band_open and event.inaxes in [button.ax for button in self.band_buttons] + [self.band_selector.ax]:
            self.page('band', -1 if event.step > 0 else 1)
        elif self.car_open and event.inaxes in [button.ax for button in self.car_buttons] + [self.car_selector.ax]:
            self.page('car', -1 if event.step > 0 else 1)

    def resize(self, _):
        width, height = self.figure.canvas.get_width_height()
        scale = max(.85, min(1.0, width / 1150, height / 680))
        for button in self.buttons:
            button.label.set_fontsize(10 * scale)
        for text in (self.info, self.state, self.sensors):
            text.set_fontsize(11 * scale)
        self.head.set_visible(width >= 850)
        self.band_count.set_fontsize(9 * scale)
        self.car_count.set_fontsize(9 * scale)

    def calibrate(self, _):
        if not self.connected or self.monitor is None:
            self.message = 'Сначала подключите повязку'
            return
        self.stop(None)
        self.calibrated = False
        self.model = None
        self.label = None
        try:
            self.calibration = Calibration(self.channels)
            self.message = self.calibration.message(time.monotonic())
            self.log_event('Калибровка начата')
        except ValueError as exc:
            self.message = str(exc)

    def begin_block(self, _):
        if self.calibration is not None:
            now = time.monotonic()
            if self.monitor and self.monitor.contact_ok() and now - self.last_psd < 1:
                self.calibration.begin(now)
            else:
                self.message = 'Дождитесь сигнала и контакта электродов'

    def selected_band(self):
        values = list(self.bands)
        return values[self.band_index] if 0 <= self.band_index < len(values) else None

    def selected_car(self):
        with self.car_lock:
            return self.cars[self.car_index] if 0 <= self.car_index < len(self.cars) else None

    def car_active(self):
        return self.car is not None and self.car.is_active()

    def connect(self, _):
        serial, car = self.selected_band(), self.selected_car()
        if not serial:
            self.message = 'Выберите повязку'
            return
        if not self.connected:
            self.message = 'Подключаем повязку'
            self.log_event(f'{self.message} {serial}')
            try:
                if self.device is None:
                    self.device = BandDevice(self.loc, serial, self.cap.get_lib())
                    self.device.set_on_connection_status_changed(self.on_connection)
                    self.device.set_on_resistances(self.on_resistances)
                    self.device.set_on_eeg(self.on_eeg)
                    self.device.set_on_psd(self.on_psd)
                self.device.connect(False)
            except (CapsuleException, OSError, ValueError) as exc:
                self.message = 'Не удалось подключить повязку. Попробуйте снова.'
                self.log_event(f'{self.message} {exc}')
                return

        if car is None or self.car_active():
            return
        if self.car is not None:
            self.car.close()
            self.car = None
        self.car_error_shown = False
        self.scan_stop.set()
        try:
            self.car = self.connect_car(self.car_devices[car['id']], self.scan_thread)
        except (OSError, ValueError) as exc:
            self.message = 'Не удалось подключить машинку. Попробуйте снова.'
            self.log_event(f'{self.message} {exc}')
            return
        self.log_event(f"Подключаем машинку {car['name']} {car['id']}")

    def disconnect(self, _):
        self.stop(None)
        self.calibration = None
        if self.car is not None:
            self.car.close()
            self.car = None
        device, self.device = self.device, None
        if device is not None:
            try:
                if self.connected:
                    if self.started:
                        device.stop()
                    device.disconnect()
            except CapsuleException as exc:
                self.log_event('Ошибка отключения повязки: ' + str(exc))
            finally:
                device.release()
        self.connected = self.started = False
        self.calibrated = False
        self.model = None
        self.monitor = None
        self.last_psd = 0
        self.last_timestamp = None
        self.label = None
        self.message = 'Устройства отключены'
        self.log_event(self.message)

    def on_connection(self, device, state):
        if self.device is None:
            return
        self.connected = getattr(state, 'value', state) == Device_Connection_Status.Device_ConnectionState_Connected
        if self.connected:
            names = device.get_channel_names()
            self.channels = [names.get_name_by_index(i) for i in range(len(names))]
            if self.model is not None and self.channels != self.model.get('channels'):
                self.model = None
                self.log_event('Каналы изменились, требуется новая калибровка')
            self.monitor = ContactMonitor(self.channels, device.get_eeg_sample_rate(), 'band')
            self.message = 'Повязка подключена'
        else:
            self.sync = False
            self.write_command('S')
            self.started = False
            self.calibrated = False
            self.model = None
            self.calibration = None
            self.last_timestamp = None
            self.last_psd = 0
            self.label = None
            self.message = 'Связь с повязкой потеряна'
        self.log_event(self.message)

    def on_resistances(self, device, packet):
        if self.monitor:
            self.monitor.update_resistances(packet)

    def on_eeg(self, device, packet):
        if self.monitor:
            for i in range(packet.get_samples_count()):
                self.monitor.update_eeg(packet, i, packet.get_channels_count())

    def on_psd(self, device, packet):
        if not self.connected:
            return
        timestamp = packet.get_timestamp()
        now = time.monotonic()
        if self.last_timestamp is not None and timestamp == self.last_timestamp:
            return
        if not math.isfinite(timestamp) or (self.last_timestamp is not None and timestamp < self.last_timestamp):
            self.label = None
            self.last_psd = 0
            return
        self.last_timestamp = timestamp
        frequencies = [packet.get_frequency(i) for i in range(packet.get_frequencies_count())]
        spectra = [[packet.get_psd(c, i) for i in range(len(frequencies))] for c in range(packet.get_channels_count())]
        try:
            values = features(frequencies, spectra)
            self.label = predict(self.model, values) if self.model is not None else None
            self.last_alpha = dict(zip(self.channels, (math.exp(float(v)) * 1e12 for v in values)))
            self.last_psd = now
            if self.calibration is not None:
                self.calibration.record(values, now)
        except (ValueError, KeyError, TypeError):
            self.label = None
            self.last_psd = 0

    def car_status(self):
        if self.car is None:
            return 'не подключена'
        return self.car.status

    def toggle(self, _):
        if self.sync:
            self.stop(None)
        elif self.calibration is not None:
            self.message = 'Сначала завершите калибровку'
        elif self.model is None:
            self.message = 'Сначала откалибруйте повязку'
        elif not self.calibrated:
            self.message = 'Сначала откалибруйте повязку в этом сеансе'
        elif not self.model.get('ready_for_pilot'):
            self.message = 'Ответы нестабильны. Повторите калибровку.'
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
        if self.car is not None:
            self.car.set(command)

    def tick(self):
        self.loc.update()
        if self.connected and not self.started:
            self.device.start()
            self.started = True
        now = time.monotonic()
        if self.car_scan_result is not None:
            result, self.car_scan_result = self.car_scan_result, None
            if not self.scan_stop.is_set():
                self.log_event(result)
                if self.message == 'Ищем устройства':
                    self.message = result
        car_status = self.car_status()
        if car_status != self.last_car_status:
            if car_status == 'ready':
                self.log_event('ESP32: пинг OK, стоп ACK')
            elif car_status in ('forward_written', 'backward_written', 'stop_written'):
                self.log_event('Машинка: ' + car_status)
            self.last_car_status = car_status
        if self.car is not None and not self.car_active() and not self.car_error_shown:
            self.sync = False
            self.car_error_shown = True
            error = self.car.error
            self.message = (f'Ошибка связи с машинкой: {error}' if error
                            else 'Машинка отключилась. Подключите ее снова.')
            self.log_event(self.message)
        signal_good = bool(self.connected and self.monitor and self.monitor.contact_ok() and now - self.last_psd < 1)
        if self.calibration is not None:
            self.calibration.tick(now, signal_good)
            if self.calibration.error:
                self.message = self.calibration.error
                self.log_event('Калибровка: ' + self.message)
                self.calibration = None
            elif self.calibration.done:
                try:
                    model = self.calibration.model()
                    model['serial'] = self.selected_band()
                    model['created_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
                    path = self.calibration.save(ROOT / 'recordings', model)
                    self.model = model
                    self.calibrated = True
                    report = model['report']
                    result = 'Калибровка готова' if model['ready_for_pilot'] else 'Ответы нестабильны'
                    self.message = (f"{result}. Открыты {report['5']['accuracy']:.0%}, "
                                    f"закрыты {report['6']['accuracy']:.0%}. "
                                    f"Ошибка до {max(report['5']['longest_error_s'], report['6']['longest_error_s']):.1f} с")
                    self.log_event('Модель сохранена: ' + str(path))
                    self.log_event(self.message)
                except (ValueError, OSError) as exc:
                    self.message = 'Ошибка калибровки: ' + str(exc)
                    self.log_event(self.message)
                self.calibration = None
            else:
                self.message = self.calibration.message(now)
        if self.monitor is not None and now - self.last_sensor_log >= 5:
            readings = {}
            for name in ('O1', 'O2', 'T3', 'T4'):
                value, timestamp = self.monitor.resistances.get(name, (None, 0))
                readings[name] = (round(value / 1000, 1) if value is not None and math.isfinite(value)
                                  and now - timestamp < 3 else None)
            self.log_event('Контакт кОм ' + json.dumps(readings, ensure_ascii=False))
            alpha = self.last_alpha if now - self.last_psd < 1 else {}
            self.log_event('Альфа 8–13 Гц мкВ² ' + json.dumps(alpha, ensure_ascii=False))
            self.last_sensor_log = now
        drive_ready = signal_good and car_status in ('ready', 'stop_written', 'forward_written', 'backward_written')
        if self.sync and not drive_ready:
            self.sync = False
            self.message = 'Свежий сигнал или связь пропали. Включите синхронизацию снова.'
            self.log_event(self.message)
        command = self.decision.update(self.label, self.sync and drive_ready, now, self.motor_power)
        label = self.label if signal_good else None
        if label != self.last_label:
            self.log_event('Состояние ' + {0: 'глаза открыты', 1: 'глаза закрыты'}.get(label, 'неизвестно'))
            self.last_label = label
        if command != self.last_command:
            self.log_event('Команда ' + command)
            self.last_command = command
        self.write_command(command)
        if now - self.last_paint >= .5:
            self.paint()
            self.last_paint = now

    def paint(self):
        if self.headless:
            return
        band = self.selected_band() or ('не выбрана' if self.bands else 'не найдена')
        selected_car = self.selected_car()
        car = selected_car['name'] if selected_car else ('не выбрана' if self.cars else 'не найдена')
        width, _ = self.figure.canvas.get_width_height()
        car_limit = 12 if width < 850 else 22
        if len(car) > car_limit:
            car = car[:car_limit - 1] + '…'
        band_state = 'подключена' if self.connected else 'не подключена'
        status = {'ready': 'подключена', 'stop_written': 'стоп отправлен',
                  'forward_written': 'вперед', 'backward_written': 'назад'}.get(self.car_status(), self.car_status())
        self.info.set_visible(not self.band_open and not self.car_open)
        self.info.set_text(f'Повязка   {band}   {band_state}\nМашинка   {car}   {status}')
        bands = list(self.bands)
        cars = list(self.cars)
        self.band_selector.label.set_text(self.selected_band() or 'Выбрать повязку')
        self.car_selector.label.set_text(car if selected_car else 'Выбрать машинку')
        self.band_count.set_text((f'{len(bands)} найдено' + (', прокрутка' if len(bands) > 4 else '')) if self.band_open else '')
        self.car_count.set_text((f'{len(cars)} найдено' + (', прокрутка' if len(cars) > 4 else '')) if self.car_open else '')
        for i, button in enumerate(self.band_buttons):
            index = self.band_page * 4 + i
            button.label.set_text(bands[index] if index < len(bands) else '—')
            button.ax.set_visible(self.band_open and index < len(bands))
            button.ax.set_facecolor('#c9e6ef' if index == self.band_index and index < len(bands) else '#e5ebee')
        for i, button in enumerate(self.car_buttons):
            index = self.car_page * 4 + i
            if index < len(cars):
                name = cars[index]['name']
                name_limit = 11 if width < 850 else 15
                if len(name) > name_limit:
                    name = name[:name_limit - 1] + '…'
                button.label.set_text(f"{index + 1}. {name}  {cars[index]['id'][-4:]}")
            else:
                button.label.set_text('—')
            button.ax.set_visible(self.car_open and index < len(cars))
            button.ax.set_facecolor('#c9e6ef' if index == self.car_index and index < len(cars) else '#e5ebee')
        now = time.monotonic()
        sensor_lines = []
        for name in ('O1', 'O2', 'T3', 'T4'):
            value, timestamp = self.monitor.resistances.get(name, (None, 0)) if self.monitor else (None, 0)
            if now - timestamp >= 3 or value is None:
                text = 'ожидаем'
                color = '#aab8bf'
            elif not math.isfinite(value):
                text = '∞'
                color = '#d55b53'
            elif value < 0:
                text = 'нет данных'
                color = '#aab8bf'
            else:
                text = f'{value / 1000:,.0f} кОм'.replace(',', ' ')
                color = '#4789a8'
            self.sensor_marks[name].set_facecolor(color)
            power = self.last_alpha.get(name)
            alpha = f'{power:.1f}' if power is not None and math.isfinite(power) and now - self.last_psd < 1 else '—'
            sensor_lines.append(f'{name}   {text} / {alpha}')
        self.sensors.set_text('\n'.join(sensor_lines))
        label = {0: 'глаза открыты', 1: 'глаза закрыты'}.get(self.label, 'ожидаем сигнал') if time.monotonic() - self.last_psd < 1 else 'ожидаем сигнал'
        self.sync_button.label.set_text('Остановить движение' if self.sync else 'Синхронизация')
        wrap = max(26, int(52 * min(1.0, width / 1000)))
        lines = textwrap.wrap(self.message, width=wrap, max_lines=3, placeholder='…')
        self.state.set_text(f'{label}\n' + '\n'.join(lines))
        self.figure.canvas.draw_idle()

    def close(self, _):
        self.scan_stop.set()
        self.disconnect(None)
        if self.scan_thread is not None:
            self.scan_thread.join(timeout=2)
        self.log.close()


def main(**options):
    app = App(**options)
    if app.target_serial or app.target_car_id:
        app.scan(None)
    plt.show()
    return app


if __name__ == '__main__':
    main()
