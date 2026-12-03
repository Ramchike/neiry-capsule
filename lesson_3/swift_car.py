import asyncio
from collections import deque
from contextlib import suppress
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import time


ROOT = Path(__file__).resolve().parents[1]
SCAN_SCRIPT = ROOT / 'tools' / 'scan_cars.swift'
BLUETOOTH_ERRORS = {
    2: 'Откройте Системные настройки → Конфиденциальность и безопасность → Bluetooth и разрешите доступ Терминалу.',
    3: 'Включите Bluetooth в системных настройках.',
    4: 'Этот Mac не поддерживает Bluetooth LE или ограничивает доступ к нему.',
    5: 'Bluetooth не успел запуститься. Проверьте запрос macOS и повторите проверку.',
}


def check_bluetooth():
    if subprocess.run(['xcrun', '--find', 'swift'], capture_output=True).returncode:
        raise OSError('Установите Xcode Command Line Tools командой xcode-select --install.')
    logs = ROOT / 'logs'
    logs.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', prefix='bluetooth-',
                                     suffix='.log', dir=logs, delete=False) as log:
        print('Лог Bluetooth:', log.name, flush=True)
        print('Проверяем доступ к Bluetooth. Если macOS спросит, нажмите «Разрешить».', flush=True)
        try:
            probe = subprocess.run(['swift', str(SCAN_SCRIPT), '--check'],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=90)
        except subprocess.TimeoutExpired as error:
            message = 'Проверка Bluetooth заняла слишком много времени. Повторите запуск.'
            log.write(message + '\n')
            raise OSError(message) from error
        log.write(probe.stdout)
        if probe.returncode:
            message = BLUETOOTH_ERRORS.get(probe.returncode, 'Swift не смог проверить Bluetooth. Откройте лог Bluetooth.')
            log.write(message + '\n')
            raise OSError(message)
        print('Bluetooth включен, доступ разрешен.', flush=True)


async def scan_cars(found, stopped):
    process = await asyncio.create_subprocess_exec(
        'swift', str(SCAN_SCRIPT), stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    diagnostics = deque(maxlen=5)
    try:
        while not stopped.is_set():
            try:
                line = await asyncio.wait_for(process.stdout.readline(), .1)
            except TimeoutError:
                continue
            if not line:
                result = await process.wait()
                if result and not stopped.is_set():
                    detail = ' '.join(diagnostics) or f'Поиск Swift завершился с кодом {result}.'
                    raise OSError(BLUETOOTH_ERRORS.get(result, detail))
                break
            try:
                car = json.loads(line)
                found(car['id'], car['name'], car['id'])
            except (ValueError, KeyError, TypeError):
                diagnostics.append(line.decode(errors='replace').strip())
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.terminate()
        await process.wait()


class SwiftCar:
    def __init__(self, device_id, scan_thread):
        if scan_thread is not None:
            scan_thread.join(timeout=2)
            if scan_thread.is_alive():
                raise OSError('Дождитесь окончания поиска машинок и повторите подключение.')
        self.command_lock = threading.Lock()
        self.directory = tempfile.TemporaryDirectory(prefix='neiry-control-')
        self.path = Path(self.directory.name)
        try:
            with (self.path / 'stderr').open('w') as stderr:
                self.process = subprocess.Popen(
                    ['swift', str(ROOT / 'tools/car_drive.swift'), device_id, self.directory.name],
                    stderr=stderr,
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
        if status.startswith('error '):
            return status.removeprefix('error ')
        return (self.path / 'stderr').read_text(errors='replace').strip() or None

    def set(self, command):
        with self.command_lock:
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
