"""Local recordings and operator controls for the guided Lesson 2 experiment."""
from collections import deque
import csv
import json
import math
import statistics
import time
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path


# Labels also identify the blocks in the exported tables.
BLOCKS = (
    ("open_1", "Глаза открыты", 20),
    ("closed_1", "Глаза закрыты", 20),
    ("open_2", "Глаза открыты", 20),
    ("closed_2", "Глаза закрыты", 20),
    ("test_open", "Проверка: глаза открыты", 20),
    ("test_closed", "Проверка: глаза закрыты", 20),
)


class ContactMonitor:
    def __init__(self, channels, sample_rate, device_mode):
        self.channels = list(channels)
        self.resistances = {}
        self.raw_windows = {ch: deque(maxlen=max(2, int(sample_rate))) for ch in channels}
        self.last_eeg = 0
        self.quality_required = device_mode == "band"

    def update_resistances(self, packet):
        now = time.monotonic()
        readings = []
        for i in range(len(packet)):
            name, value = packet.get_channel_name(i), packet.get_value(i)
            self.resistances[name] = (value, now)
            readings.append((name, value, now))
        return readings

    def update_eeg(self, packet, index, channel_count):
        raw = [packet.get_raw_value(ch, index) for ch in range(channel_count)]
        self.last_eeg = time.monotonic()
        for name, value in zip(self.channels, raw, strict=True):
            self.raw_windows[name].append(value)
        return raw

    def contact_ok(self):
        if not self.quality_required:
            return True
        now = time.monotonic()
        required = {"T3", "T4", "O1", "O2"}
        if not required.issubset(self.channels) or now - self.last_eeg > 2:
            return False
        for name in required:
            value, ts = self.resistances.get(name, (float("inf"), 0))
            buf = self.raw_windows[name]
            if not (math.isfinite(value) and value >= 0 and now - ts < 3
                    and len(buf) == buf.maxlen and all(math.isfinite(v) for v in buf)
                    and max(buf) > min(buf)):
                return False
        return True


class LessonSession(ContactMonitor):
    def __init__(self, root, channels, sample_rate, device_mode, files: ExitStack):
        super().__init__(channels, sample_rate, device_mode)
        self.path = Path(root) / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.path.mkdir(parents=True, mode=0o700)
        self.start = time.monotonic()
        self.index = 0
        self.block_start = None
        self.done = False
        self.threshold = None
        self.error = None
        self.alpha = {label: [] for label, _, _ in BLOCKS}
        self.eeg_count = self.psd_count = self.block_eeg = 0
        self.handles = []
        self.meta = dict(channels=self.channels, sample_rate_hz=sample_rate, device=device_mode,
                         started_at=datetime.now().astimezone().isoformat())

        def table(name, columns):
            handle = files.enter_context((self.path / name).open("x", newline="", encoding="utf-8"))
            self.handles.append(handle)
            writer = csv.writer(handle)
            writer.writerow(columns)
            return writer

        self.eeg = table("eeg.csv", ["device_ms", "block"] +
                         [f"raw_{ch}" for ch in channels] + [f"processed_{ch}" for ch in channels])
        self.psd = table("psd.csv", ["device_ms", "block", "hz", *channels])
        self.metrics = table("alpha.csv", ["device_ms", "block", "alpha_V2", "threshold_V2", "progress_pct"])
        self.contacts = table("contacts.csv", ["elapsed_s", "channel", "ohms"])
        self.events = table("events.csv", ["elapsed_s", "event", "block"])
        self.event("session_start")
        self.save_summary()
        print("Папка записи:", self.path)

    def record_resistances(self, packet):
        for name, value, now in self.update_resistances(packet):
            self.contacts.writerow([now - self.start, name, value if math.isfinite(value) else ""])

    @property
    def label(self):
        return BLOCKS[self.index][0] if self.block_start is not None else "waiting"

    def event(self, action):
        self.events.writerow([round(time.monotonic() - self.start, 3), action, self.label])
        for handle in self.handles:
            handle.flush()
        print(action, self.label)

    def save_summary(self):
        summary = dict(self.meta, completed=self.done, error=self.error, threshold_V2=self.threshold,
                       eeg_samples=self.eeg_count, psd_packets=self.psd_count)
        summary["blocks"] = {
            label: dict(packets=len(values), median_alpha_V2=statistics.median(values),
                        fraction_at_or_above_threshold=(sum(v >= self.threshold for v in values) / len(values)
                                                        if self.threshold is not None else None))
            for label, values in self.alpha.items() if values
        }
        temp = self.path / "summary.tmp"
        temp.write_text(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
        temp.replace(self.path / "summary.json")

    def message(self):
        if self.error:
            return "Ошибка записи. Закройте окно и проверьте лог."
        if self.done:
            return "Урок завершен. Данные сохранены. Можно закрыть окно."
        if not self.contact_ok():
            return "Проверьте T3, T4, O1, O2: нужен свежий конечный контакт и меняющаяся ЭЭГ."
        _, cue, duration = BLOCKS[self.index]
        if self.block_start is None:
            if not self.eeg_count or not self.psd_count:
                return "Ждем ЭЭГ и спектр. Проверьте повязку."
            return f"{self.index + 1}/6. {cue}. Дайте команду участнику и нажмите Enter."
        remaining = max(0, math.ceil(duration - (time.monotonic() - self.block_start)))
        return f"{self.index + 1}/6. {cue}. Осталось {remaining} с."

    def begin_block(self):
        if self.done or self.error or self.block_start is not None or not (self.eeg_count and self.psd_count) or not self.contact_ok():
            return
        self.block_start = time.monotonic()
        self.block_eeg = self.eeg_count
        self.event("begin")

    def tick(self):
        if self.block_start is None or self.error:
            return
        if not self.contact_ok():
            self.error = "Потерян контакт во время блока. Поправьте повязку и запишите новый сеанс."
            self.event("contact_lost")
            self.save_summary()
            return
        label, _, duration = BLOCKS[self.index]
        if time.monotonic() - self.block_start < duration:
            return
        if len(self.alpha[label]) < 2 or self.eeg_count == self.block_eeg:
            self.error = "Недостаточно пакетов ЭЭГ или PSD в блоке " + label
            self.event("insufficient_data")
            self.save_summary()
            return
        self.event("end")
        self.block_start = None
        self.index += 1
        if self.index == 4:
            opened = self.alpha["open_1"] + self.alpha["open_2"]
            closed = self.alpha["closed_1"] + self.alpha["closed_2"]
            self.threshold = (statistics.median(opened) + statistics.median(closed)) / 2
            print("Порог по калибровке:", self.threshold, "В²")
        self.done = self.index == len(BLOCKS)
        self.save_summary()

    def record_eeg(self, packet, index, processed):
        raw = self.update_eeg(packet, index, len(processed))
        if self.error or not self.contact_ok():
            return
        self.eeg.writerow([packet.get_timestamp(index), self.label, *raw, *processed])
        self.eeg_count += 1

    def record_psd(self, timestamp, frequencies, spectra, power, progress):
        if self.error or not self.contact_ok():
            return
        for frequency, values in zip(frequencies, zip(*spectra, strict=True), strict=True):
            self.psd.writerow([timestamp, self.label, frequency, *values])
        self.psd_count += 1
        self.metrics.writerow([timestamp, self.label, power, self.threshold, progress])
        if self.block_start is not None and math.isfinite(power):
            self.alpha[self.label].append(power)
        for handle in self.handles:
            handle.flush()

    def finish(self):
        self.event("session_end")
        self.save_summary()
