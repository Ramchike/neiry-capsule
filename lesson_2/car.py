"""Nordic UART transport for the course main_car.py firmware."""
import argparse
import asyncio
import threading
import time

RX = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"
SERVICE = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"


class Decision:
    def __init__(self, confirmation=1.0):
        self.confirmation = confirmation
        self.since = None

    def command(self, closed, good, now):
        if not good or not closed:
            self.since = None
            return "S"
        if self.since is None:
            self.since = now
        return "F,30" if now - self.since >= self.confirmation else "S"


class Car:
    def __init__(self, name=None, live=False):
        if live and not name:
            raise ValueError("CAPSULE_CAR_NAME is required for live control")
        self.name, self.live = name, live
        self.command, self.updated = "S", 0
        self.stopping = threading.Event()
        self.error = None
        self.thread = threading.Thread(target=self.worker, daemon=True)
        self.thread.start()

    def set(self, command):
        if self.error:
            raise RuntimeError(self.error)
        self.command, self.updated = command, time.monotonic()

    def worker(self):
        try:
            asyncio.run(self.stream())
        except Exception as exc:
            self.error = str(exc)
            print("CAR ERROR:", self.error, flush=True)

    async def stream(self):
        if not self.live:
            previous = None
            while not self.stopping.is_set():
                cmd = self.command if time.monotonic() - self.updated < 1.5 else "S"
                if cmd != previous:
                    print("CAR DRY RUN:", cmd, flush=True)
                    previous = cmd
                await asyncio.sleep(.2)
            return
        from bleak import BleakClient, BleakScanner
        devices = await BleakScanner.discover(timeout=10)
        matches = [d for d in devices if d.name == self.name]
        if len(matches) != 1:
            raise RuntimeError("Expected one car named " + self.name)
        async with BleakClient(matches[0]) as client:
            try:
                await client.write_gatt_char(RX, b"S", response=True)
                while not self.stopping.is_set():
                    cmd = self.command if time.monotonic() - self.updated < 1.5 else "S"
                    await asyncio.wait_for(client.write_gatt_char(RX, cmd.encode(), response=True), 1)
                    await asyncio.sleep(.2)
            finally:
                await asyncio.wait_for(client.write_gatt_char(RX, b"S", response=True), 1)

    def close(self):
        self.stopping.set()
        self.thread.join(timeout=3)


async def scan():
    from bleak import BleakScanner
    devices = await BleakScanner.discover(timeout=10, return_adv=True)
    found = 0
    for device, adv in devices.values():
        if SERVICE.lower() in [u.lower() for u in adv.service_uuids] or any(
                term in (adv.local_name or device.name or "").lower()
                for term in ("neuro", "capsule", "neiry", "airship")):
            found += 1
            print(adv.local_name or device.name, device.address, flush=True)
    if not found:
        print("Подходящие устройства не найдены")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scan", action="store_true")
    parser.add_argument("--name")
    parser.add_argument("--command", choices=["T", "S", "F,30"], default="T")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.scan:
        asyncio.run(scan())
    else:
        async def probe():
            if not args.live:
                print("CAR DRY RUN:", args.command)
                print("CAR DRY RUN: S")
                return
            if not args.name:
                raise ValueError("--name is required")
            from bleak import BleakClient, BleakScanner
            devices = await BleakScanner.discover(timeout=10)
            matches = [d for d in devices if d.name == args.name]
            if len(matches) != 1:
                raise ValueError("Expected exactly one matching car")
            async with BleakClient(matches[0]) as client:
                try:
                    await client.write_gatt_char(RX, b"S", response=True)
                    await client.write_gatt_char(RX, args.command.encode(), response=True)
                    print("Sent:", args.command)
                    await asyncio.sleep(1)
                finally:
                    await client.write_gatt_char(RX, b"S", response=True)
        asyncio.run(probe())
