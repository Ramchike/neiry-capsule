import asyncio
import contextlib
import threading
import time

from bleak import BleakClient, BleakScanner


UART_RX = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"
UART_TX = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"
SCAN_SECONDS = 5
WRITE_TIMEOUT = 1
COMMAND_INTERVAL = .35
COMMAND_TIMEOUT = 1
DRIVE_STATUS = {"F": "forward_written", "B": "backward_written"}


def command_status(command):
    if command == "S":
        return "stop_written"
    direction, _, power = command.partition(",")
    if direction in DRIVE_STATUS and power.isascii() and power.isdecimal() and len(power) <= 3:
        if 1 <= int(power) <= 100:
            return DRIVE_STATUS[direction]
    return None


async def scan_cars(found, stopped):
    def on_detected(device, advertisement):
        name = advertisement.local_name or device.name or ""
        if name.lower().startswith("neuro_car_"):
            found(device.address, name, device)

    async with BleakScanner(on_detected):
        deadline = time.monotonic() + SCAN_SECONDS
        while not stopped.is_set() and time.monotonic() < deadline:
            await asyncio.sleep(.05)


class BluetoothCar:
    def __init__(self, device, scan_thread=None):
        self.device = device
        self.scan_thread = scan_thread
        self.status = "подключаем"
        self.error = None
        self.stopping = threading.Event()
        self.command = ("S", 0)
        self.loop = None
        self.changed = None
        self.thread = threading.Thread(target=self.worker, daemon=True)
        self.thread.start()

    def is_active(self):
        return self.thread.is_alive()

    def worker(self):
        try:
            if self.scan_thread is not None:
                self.scan_thread.join(timeout=2)
                if self.scan_thread.is_alive():
                    raise TimeoutError("Поиск машинок еще не закончен")
            if not self.stopping.is_set():
                asyncio.run(self.stream())
        except Exception as error:
            self.error = str(error) or type(error).__name__
        finally:
            self.status = "связь потеряна"

    def wake(self):
        if self.loop is not None:
            with contextlib.suppress(RuntimeError):
                self.loop.call_soon_threadsafe(self.changed.set)

    def set(self, command):
        previous, _ = self.command
        self.command = (command, time.monotonic())
        if command != previous:
            self.wake()

    async def write(self, client, command):
        await asyncio.wait_for(client.write_gatt_char(UART_RX, command.encode(), response=True), WRITE_TIMEOUT)

    async def expect(self, client, expected):
        deadline = time.monotonic() + WRITE_TIMEOUT
        try:
            while time.monotonic() < deadline:
                remaining = deadline - time.monotonic()
                reply = await asyncio.wait_for(client.read_gatt_char(UART_TX), max(.001, remaining))
                if reply.strip() == expected:
                    return
                await asyncio.sleep(.05)
        except TimeoutError:
            pass
        raise TimeoutError(f"Машинка не ответила {expected.decode()}")

    async def confirm_stop(self, client):
        await self.write(client, "S")
        # TX хранит последний ответ. Пинг отделяет новый ACK от предыдущего.
        await self.write(client, "T")
        await self.expect(client, b"OK")
        await self.write(client, "S")
        await self.expect(client, b"ACK")

    async def stream(self):
        self.changed = asyncio.Event()
        self.loop = asyncio.get_running_loop()
        async with BleakClient(self.device, disconnected_callback=lambda _: self.changed.set(), timeout=6) as client:
            try:
                await self.confirm_stop(client)
                self.status = "ready"
                last_command = "S"
                while not self.stopping.is_set():
                    if not client.is_connected:
                        raise ConnectionError("Машинка отключилась")
                    self.changed.clear()
                    command, updated = self.command
                    remaining = updated + COMMAND_TIMEOUT - time.monotonic()
                    status = command_status(command)
                    if status is None or remaining <= 0:
                        command = "S"
                        status = "stop_written"
                    if command == "S" and last_command != "S":
                        await self.confirm_stop(client)
                    else:
                        await self.write(client, command)
                    if command != last_command:
                        self.status = status
                        last_command = command
                    delay = COMMAND_INTERVAL if command == "S" else min(COMMAND_INTERVAL, remaining)
                    try:
                        await asyncio.wait_for(self.changed.wait(), delay)
                    except TimeoutError:
                        pass
            finally:
                if client.is_connected:
                    with contextlib.suppress(Exception):
                        await self.write(client, "S")

    def close(self):
        self.stopping.set()
        self.wake()
        self.thread.join(timeout=3)
