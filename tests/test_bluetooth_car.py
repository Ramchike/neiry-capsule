import asyncio
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lesson_2.control import App, Decision
from lesson_3 import bluetooth_car


class ESP32:
    def __init__(self, device, disconnected_callback, timeout):
        self.device = device
        self.disconnected_callback = disconnected_callback
        self.is_connected = False
        self.commands = []
        self.reply = b"ACK"
        self.loop = None

    async def __aenter__(self):
        self.loop = asyncio.get_running_loop()
        self.is_connected = True
        return self

    async def __aexit__(self, *exc):
        self.is_connected = False

    async def write_gatt_char(self, uuid, payload, response):
        assert uuid == bluetooth_car.UART_RX and response
        command = payload.decode()
        self.commands.append(command)
        if command == "T":
            self.reply = b"OK\n"
        else:
            self.reply = b"ACK\n"

    async def read_gatt_char(self, uuid):
        assert uuid == bluetooth_car.UART_TX
        return self.reply

    def disconnect(self):
        def disconnected():
            self.is_connected = False
            self.disconnected_callback(self)
        self.loop.call_soon_threadsafe(disconnected)


class BleakTest(unittest.TestCase):
    def wait_for(self, condition):
        deadline = time.monotonic() + 2
        while not condition() and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertTrue(condition())

    def test_move_both_ways_stop_on_stale_input_and_report_disconnect(self):
        board = ESP32("red-id", None, 6)

        def connect(device, disconnected_callback, timeout):
            self.assertEqual(device, board.device)
            board.disconnected_callback = disconnected_callback
            return board

        with patch.object(bluetooth_car, "BleakClient", connect), \
                patch.object(bluetooth_car, "COMMAND_TIMEOUT", .15), \
                patch.object(bluetooth_car, "COMMAND_INTERVAL", .01):
            car = bluetooth_car.BluetoothCar("red-id")
            try:
                self.wait_for(lambda: car.status == "ready")
                self.assertEqual(board.commands[:3], ["S", "T", "S"])
                car.set("F,100")
                self.wait_for(lambda: car.status == "forward_written")
                car.set("B,100")
                self.wait_for(lambda: car.status == "backward_written")
                self.wait_for(lambda: car.status == "stop_written")
                reverse = board.commands.index("B,100")
                stop = board.commands.index("S", reverse)
                self.assertEqual(board.commands[stop:stop + 3], ["S", "T", "S"])
                car.set("F,100")
                self.wait_for(lambda: car.status == "forward_written")
                board.disconnect()
                self.wait_for(lambda: car.status == "связь потеряна")
                self.assertEqual(car.error, "Машинка отключилась")
                sent = list(board.commands)
                car.set("B,100")
            finally:
                car.close()
            self.assertFalse(car.thread.is_alive())
            self.assertEqual(board.commands, sent)

    def test_no_start_when_firmware_does_not_reply_to_ping(self):
        board = ESP32("red-id", None, 6)

        async def old_ack(uuid):
            return b"ACK\n"

        board.read_gatt_char = old_ack
        with patch.object(bluetooth_car, "BleakClient", return_value=board), \
                patch.object(bluetooth_car, "WRITE_TIMEOUT", .06):
            car = bluetooth_car.BluetoothCar("red-id")
            try:
                self.wait_for(lambda: car.error is not None)
                self.assertEqual(car.status, "связь потеряна")
                self.assertIn("OK", car.error)
                self.assertEqual(set(board.commands), {"S", "T"})
            finally:
                car.close()

    def test_scan_distinguishes_two_cars_with_the_same_name(self):
        app = App.__new__(App)
        app.car_lock = threading.Lock()
        app.car_devices, app.cars = {}, []
        app.car_index = -1
        app.target_car_id = "second"
        stopped = threading.Event()

        class Scanner:
            def __init__(self, callback):
                self.callback = callback

            async def __aenter__(self):
                for device_id, name in (("first", "neuro_car_red"), ("second", "neuro_car_red"),
                                        ("first", "neuro_car_red"), ("head", "Headband")):
                    self.callback(SimpleNamespace(address=device_id, name=None), SimpleNamespace(local_name=name))
                stopped.set()

            async def __aexit__(self, *exc):
                pass

        with patch.object(bluetooth_car, "BleakScanner", Scanner):
            asyncio.run(bluetooth_car.scan_cars(app.add_bleak_car, stopped))
        self.assertEqual(list(app.car_devices), ["first", "second"])
        self.assertEqual(app.selected_car()["id"], "second")

    def test_controls_keep_unstable_calibration_locked(self):
        app = App.__new__(App)
        app.sync, app.connected, app.calibrated = False, True, True
        app.calibration = None
        app.model = {"ready_for_pilot": False}
        app.car_status = lambda: "ready"
        app.log_event = lambda message: None
        app.toggle(None)
        self.assertFalse(app.sync)
        app.model["ready_for_pilot"] = True
        app.toggle(None)
        self.assertTrue(app.sync)

    def test_loss_of_contact_requires_manual_restart(self):
        app = App.__new__(App)
        app.headless = True
        app.use_bleak = True
        app.loc = SimpleNamespace(update=lambda: None)
        app.started = app.connected = app.sync = True
        app.monitor = SimpleNamespace(contact_ok=lambda: False)
        app.car = app.calibration = None
        app.car_status = lambda: "ready"
        app.last_car_status = "ready"
        now = time.monotonic()
        app.last_psd = app.last_sensor_log = app.last_paint = now
        app.label = app.last_label = 0
        app.last_command = "F,100"
        app.log_event = lambda message: None
        commands = []
        app.write_command = commands.append
        app.decision = Decision()
        app.decision.update(0, True, now - 1)
        app.decision.update(0, True, now - .5)

        app.tick()
        self.assertFalse(app.sync)
        app.monitor.contact_ok = lambda: True
        app.tick()
        self.assertEqual(commands, ["S", "S"])
