"""Use the original macOS bench transport from the working repository."""
import argparse
import asyncio
from contextlib import suppress
from functools import partial
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lesson_2.control import App, main as open_matplotlib


async def scan_cars(found, stopped):
    process = await asyncio.create_subprocess_exec(
        'swift', str(ROOT / 'tools/scan_cars.swift'), stdout=asyncio.subprocess.PIPE,
    )
    try:
        while not stopped.is_set():
            try:
                line = await asyncio.wait_for(process.stdout.readline(), .1)
            except TimeoutError:
                continue
            if not line:
                break
            try:
                car = json.loads(line)
                found(car['id'], car['name'], car['id'])
            except (ValueError, KeyError, TypeError):
                continue
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.terminate()
        await process.wait()


class SwiftCar:
    def __init__(self, device_id, _scan_thread):
        self.directory = tempfile.TemporaryDirectory(prefix='neiry-control-')
        self.path = Path(self.directory.name)
        try:
            self.process = subprocess.Popen(
                ['swift', str(ROOT / 'tools/car_drive.swift'), device_id, self.directory.name],
            )
        except OSError:
            self.directory.cleanup()
            raise

    def is_active(self):
        return self.process.poll() is None

    def read_status(self):
        try:
            return (self.path / 'status').read_text().strip()
        except FileNotFoundError:
            return 'подключаем'

    @property
    def status(self):
        return self.read_status() if self.is_active() else 'связь потеряна'

    @property
    def error(self):
        status = self.read_status()
        return status.removeprefix('error ') if status.startswith('error ') else None

    def set(self, command):
        if self.is_active():
            temporary = self.path / 'command.tmp'
            temporary.write_text(command)
            temporary.replace(self.path / 'command')

    def close(self):
        try:
            if self.is_active():
                self.set('S')
                time.sleep(.5)
                with suppress(ProcessLookupError):
                    self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2)
        finally:
            self.directory.cleanup()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--matplotlib', action='store_true')
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.exit(1, 'Стендовый режим Swift работает на macOS.\n')

    if args.matplotlib:
        open_matplotlib(scan_for_cars=scan_cars, connect_car=SwiftCar)
    else:
        from lesson_2.dashboard import main as open_dashboard
        open_dashboard(app_factory=partial(App, scan_for_cars=scan_cars, connect_car=SwiftCar))


if __name__ == '__main__':
    main()
