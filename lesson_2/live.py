"""One Capsule connection for inspection, guided recording, and a single bench pulse."""
import argparse
from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lesson_2.model import features, predict
from lesson_2.session import ContactMonitor, LessonSession

ROOT = Path(__file__).resolve().parents[1]
HOLD_SECONDS = 1.0
PSD_TIMEOUT = 1.0
ARM_TIMEOUT = 20.0


class PulseGate:
    def __init__(self):
        self.open_since = None
        self.closed_since = None
        self.deadline = None

    def arm(self, now):
        if self.deadline is not None or self.open_since is None or now - self.open_since < HOLD_SECONDS:
            return False
        self.deadline = now + ARM_TIMEOUT
        return True

    def update(self, label, now):
        if label == 0:
            if self.open_since is None:
                self.open_since = now
        else:
            self.open_since = None

        if label == 1:
            if self.closed_since is None:
                self.closed_since = now
        else:
            self.closed_since = None

        if self.deadline is None:
            return False
        if label not in (0, 1) or now >= self.deadline:
            self.deadline = None
            return False
        if self.closed_since is not None and now - self.closed_since >= HOLD_SECONDS:
            self.deadline = None
            return True
        return False


class CartBench:
    def __init__(self, name):
        self.directory = tempfile.TemporaryDirectory(prefix="neiry-bench-")
        self.trigger = Path(self.directory.name) / "pulse"
        self.ready_file = self.trigger.with_suffix(".ready")
        self.requested = False
        try:
            self.process = subprocess.Popen(
                ["swift", str(ROOT / "tools/car_bench.swift"), name, str(self.trigger)]
            )
        except BaseException:
            self.directory.cleanup()
            raise

    def ready(self):
        return (not self.requested and self.process.poll() is None
                and self.ready_file.is_file())

    def pulse(self):
        if not self.ready():
            return False
        self.trigger.touch(mode=0o600, exist_ok=False)
        self.requested = True
        return True

    def close(self):
        try:
            if self.requested:
                # The native helper owns the stop and acknowledgment after a trigger.
                self.process.wait(timeout=12)
            else:
                if self.process.poll() is None:
                    self.process.terminate()
                self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            print("Таймаут проверки. Если колеса движутся, выключите питание машинки.")
        finally:
            self.directory.cleanup()


class LiveSession:
    def __init__(self, mode, model, cart_name):
        self.mode = mode
        self.model = model
        self.cart_name = cart_name
        self.recording = None
        self.recording_files = None
        self.bench = None
        self.gate = PulseGate()
        self.connected = False
        self.label = None
        self.psd_timestamp = None
        self.psd_received = None
        self.notice = ""

    def configure(self, channels, sample_rate):
        self.channels = channels
        self.sample_rate = sample_rate
        self.monitor = ContactMonitor(channels, sample_rate, self.mode)
        if self.model is not None:
            if self.model.get("channels") != channels:
                raise ValueError("Каналы устройства и модели не совпадают.")
            if not {"T3", "T4", "O1", "O2"}.issubset(channels):
                raise ValueError("Для живой модели нужны каналы T3, T4, O1, O2.")
        self.connected = True

    def connection_changed(self, connected):
        self.connected = connected
        if not connected:
            self.monitor = ContactMonitor(self.channels, self.sample_rate, self.mode)
            self.psd_received = None
            self.psd_timestamp = None
            self.label = None
            self.update_gate(time.monotonic())

    def active_recording(self):
        return self.recording_files is not None and not self.recording.error

    def record_resistances(self, packet):
        for _ in self.monitor.update_resistances(packet):
            pass
        self.write_recording("record_resistances", packet)

    def record_eeg(self, packet, index, processed):
        self.monitor.update_eeg(packet, index, len(processed))
        self.write_recording("record_eeg", packet, index, processed)

    def record_psd(self, timestamp, frequencies, spectra, power, progress):
        now = time.monotonic()
        if not math.isfinite(timestamp) or (
            self.psd_timestamp is not None and timestamp <= self.psd_timestamp
        ):
            self.psd_received = None
            self.label = None
            self.update_gate(now)
            return
        if self.psd_received is None or now - self.psd_received >= PSD_TIMEOUT:
            self.update_gate(now)
        self.psd_timestamp = timestamp
        self.psd_received = now
        if self.model is not None:
            try:
                result = predict(self.model, features(frequencies, spectra))
                self.label = result if result in (0, 1) else None
            except ValueError:
                self.label = None
            self.update_gate(now)
        self.write_recording("record_psd", timestamp, frequencies, spectra, power, progress)

    def write_recording(self, method, *args):
        if self.active_recording():
            try:
                getattr(self.recording, method)(*args)
            except (OSError, ValueError) as exc:
                self.recording.error = str(exc)
                print("Ошибка локальной записи:", repr(exc))

    def contact_ok(self, now):
        return (self.connected and self.psd_received is not None
                and now - self.psd_received < PSD_TIMEOUT and self.monitor.contact_ok())

    def update_gate(self, now):
        was_armed = self.gate.deadline is not None
        if self.gate.update(self.label if self.contact_ok(now) else None, now):
            try:
                requested = self.bench is not None and self.bench.pulse()
            except OSError as exc:
                self.notice = "Не удалось запросить импульс."
                print(self.notice, exc)
                return
            self.notice = ("Импульс запрошен. Ждем подтверждение стопа." if requested
                           else "Стенд потерял готовность. Импульс отменен.")
            print(self.notice)
        elif was_armed and self.gate.deadline is None:
            self.notice = "Импульс отменен. Проверьте сигнал и снова подготовьте стенд."

    def attach(self, figure):
        figure.canvas.manager.set_window_title("Neiry — живая сессия")
        figure.subplots_adjust(top=0.90)
        self.status = figure.suptitle("Ожидаем ЭЭГ и спектр", fontsize=11)
        figure.canvas.mpl_connect("key_press_event", self.key_pressed)

    def key_pressed(self, event):
        if event.key == "1":
            if self.bench is None and self.recording_files is None:
                try:
                    self.start_recording()
                except OSError as exc:
                    self.notice = f"Не удалось начать запись: {exc}"
        elif event.key == "enter" and self.active_recording():
            self.recording.begin_block()
        elif event.key == "2":
            if self.cart_name and self.bench is None and self.recording_files is None:
                try:
                    self.bench = CartBench(self.cart_name)
                    self.notice = "Ищем машинку и подтверждаем стоп."
                except OSError as exc:
                    self.notice = f"Не удалось запустить Swift: {exc}"
        elif event.key == "3" and self.bench is not None and self.bench.ready():
            now = time.monotonic()
            if self.gate.deadline is None and self.contact_ok(now) and self.label == 0 and self.gate.arm(now):
                self.notice = "Разрешен один импульс. Можно дать команду закрыть глаза."
            elif self.gate.deadline is None:
                self.notice = "Удерживайте глаза открытыми до устойчивого распознавания."

    def start_recording(self):
        with ExitStack() as files:
            recording = LessonSession(
                ROOT / "recordings", self.channels, self.sample_rate, self.mode, files
            )
            files.callback(recording.finish)
            self.recording = recording
            self.recording_files = files.pop_all()
            self.notice = ""

    def finish_recording(self):
        if self.recording_files is not None:
            files, self.recording_files = self.recording_files, None
            files.close()

    def tick(self):
        now = time.monotonic()
        if not self.contact_ok(now):
            self.update_gate(now)
        if self.bench is not None:
            result = self.bench.process.poll()
            if result is not None:
                self.notice = ("Стоп подтвержден ESP32." if result == 0
                               else "Стенд не подтвердил стоп. Проверьте питание и лог.")
                print(self.notice)
                self.bench.close()
                self.bench = None
                self.gate.deadline = None
            elif self.bench.ready() and self.gate.deadline is None:
                if not self.notice.startswith(("Удерживайте", "Импульс отменен")):
                    self.notice = "Стоп подтвержден. Откройте глаза и нажмите 3, чтобы разрешить импульс."
        if self.recording_files is not None:
            if not self.recording.error:
                self.recording.tick()
            self.notice = self.recording.message()
            if self.recording.done or self.recording.error:
                self.finish_recording()
                self.notice = ("Запись завершена. Графики продолжают работать."
                               if self.recording.done else f"Запись остановлена: {self.recording.error}")
        contact = "контакт в норме" if self.contact_ok(now) else "ждем свежий сигнал"
        label = {0: "глаза открыты", 1: "глаза закрыты"}.get(self.label, "состояние глаз неизвестно")
        if self.model is None or not self.contact_ok(now):
            label = "просмотр"
        if self.gate.closed_since is not None and now - self.gate.closed_since >= HOLD_SECONDS:
            label += ". Критерий импульса выполнен."
        controls = "1 начать запись после согласия"
        if self.cart_name:
            controls += "\n2 подготовить стенд"
        self.status.set_text(f"{contact}, {label}\n{self.notice or controls}")

    def close(self):
        try:
            if self.bench is not None:
                self.bench.close()
        finally:
            self.finish_recording()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, help="Local model.json for this participant")
    parser.add_argument("--car", help="Exact name of the cart on the bench (macOS)")
    args = parser.parse_args()
    mode = os.getenv("CAPSULE_DEVICE", "band")
    if mode == "band" and not os.getenv("CAPSULE_SERIAL"):
        parser.error("Укажите серийный номер повязки в CAPSULE_SERIAL.")
    if args.model and mode != "band":
        parser.error("Живая модель требует физическую повязку.")
    if args.car and (args.model is None or sys.platform != "darwin"):
        parser.error("Стенд требует модель и macOS.")
    model = json.loads(args.model.read_text()) if args.model else None
    if args.model and (not isinstance(model, dict)
                       or model.get("device") != "band" or not model.get("ready_for_pilot")):
        parser.error("Требуется прошедшая проверку локальная модель для повязки.")

    from lesson_2.eeg_progressbar_control import run_device
    with ExitStack() as files:
        live = LiveSession(mode, model, args.car)
        files.callback(live.close)
        run_device(files, interaction=live)


if __name__ == "__main__":
    main()
