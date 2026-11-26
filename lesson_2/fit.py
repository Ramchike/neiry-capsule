"""Live electrode placement guide. Run with CAPSULE_SERIAL set to the headband."""
from collections import deque
from pathlib import Path
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import time

import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Ellipse, Polygon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from CapsuleSDK.Capsule import Capsule, Capsule_Log_Level
from CapsuleSDK.Device import Device
from CapsuleSDK.DeviceLocator import DeviceLocator
from CapsuleSDK.DeviceType import DeviceType

SITES = {
    "T3": ("Левый висок", .25, .52),
    "T4": ("Правый висок", .75, .52),
    "O1": ("Затылок слева", .36, .27),
    "O2": ("Затылок справа", .64, .27),
}
INK, MUTED, ALERT, MEASURED = "#182b38", "#526570", "#a53522", "#176457"


def main():
    serial = os.environ.get("CAPSULE_SERIAL")
    if not serial:
        raise SystemExit("Укажите серийный номер повязки в CAPSULE_SERIAL.")
    fig, (head, panel) = plt.subplots(1, 2, figsize=(11.2, 6.5), gridspec_kw={"width_ratios": [1, 1.05]})
    fig.canvas.manager.set_window_title("Neiry: настройка электродов")
    fig.subplots_adjust(left=.025, right=.98, top=.86, bottom=.21, wspace=.01)
    fig.text(.045, .94, "Настройка электродов", fontsize=21, color=INK, weight="bold")
    status = fig.text(.046, .89, "Подготовка Bluetooth…", color=MUTED, fontsize=11)
    for ax in (head, panel):
        ax.set(xlim=(0, 1), ylim=(0, 1))
        ax.axis("off")
    head.set_aspect("equal")
    head.add_patch(Ellipse((.5, .53), .65, .81, facecolor="#eaf2f1", edgecolor=MUTED))
    for x in (.16, .84):
        head.add_patch(Ellipse((x, .54), .045, .13, color="#bccdca"))
    head.add_patch(Polygon([(.46, .92), (.5, .99), (.54, .92)], closed=True, color=MUTED))
    head.text(.5, .81, "FRONT (лоб)", ha="center", color=INK, weight="bold")
    head.text(.5, .08, "Вид сверху, нос вверху", ha="center", color=MUTED)
    dots, numbers, signals = {}, {}, {}
    for row, (name, (place, x, y)) in enumerate(SITES.items()):
        dots[name] = Circle((x, y), .065, facecolor=MUTED)
        head.add_patch(dots[name])
        head.text(x, y, name, ha="center", va="center", color="white", weight="bold")
        top = .91 - row * .228
        panel.text(.04, top, f"{name}   {place}", color=INK, weight="bold", fontsize=15)
        numbers[name] = panel.text(.04, top - .076, "Ожидаю данные", color=MUTED, fontsize=13)
        signals[name] = panel.text(.04, top - .136, "", color=MUTED, fontsize=10)
    fig.text(.045, .125, "Поставь FRONT по центру лба. Раздвинь волосы под электродом, где видишь ∞.", fontsize=12)
    fig.text(.045, .072, "Мягко прижми его к коже на 10 секунд. Отпусти и посмотри, сохраняется ли число.", fontsize=12)

    with tempfile.TemporaryDirectory() as tmp:
        state_path = Path(tmp) / "state.json"
        worker = None
        def paint(now):
            data = {}
            if state_path.exists():
                data = json.loads(state_path.read_text())
            connected = now - data.get("tick", 0) < 3
            for name in SITES:
                value, ts = data.get("ohms", {}).get(name, (None, 0))
                fresh = connected and now - ts < 3 and ts > 0
                label, color = "Ожидаю данные", MUTED
                if fresh:
                    if value is not None and value >= 0:
                        label, color = f"Контакт: {value / 1000:,.0f} кОм".replace(",", " "), MEASURED
                    else:
                        label, color = "∞  Проверь контакт", ALERT
                numbers[name].set_text(label)
                numbers[name].set_color(color)
                dots[name].set_facecolor(color)
                signals[name].set_text(data.get("quality", {}).get(name, "") if connected else "")
            status.set_text(f"Headband {serial}   |   Измерение в реальном времени" if connected
                            else f"Ищу Headband {serial}…")
            fig.canvas.draw_idle()

        def refresh():
            nonlocal worker
            if worker is None or worker.poll() is not None:
                worker = subprocess.Popen([sys.executable, "-Bu", __file__, "--read", str(state_path)])
            paint(time.monotonic())

        timer = fig.canvas.new_timer(interval=500)
        timer.add_callback(refresh)
        timer.start()
        try:
            plt.show()
        finally:
            timer.stop()
            if worker is not None and worker.poll() is None:
                worker.terminate()
                try:
                    worker.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    worker.wait()


def read_device(serial, state_path):
    cap = Capsule(str(ROOT / "CapsuleSDK/libCapsuleClient.dylib"))
    cap.set_log_level(Capsule_Log_Level.Error)
    loc = DeviceLocator(cap.get_lib())
    device = None
    connected = started = lost = False
    names = []
    readings = {}
    raw = {name: deque(maxlen=250) for name in SITES}
    last_eeg = 0
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)

    def on_list(locator, devices, reason):
        nonlocal device
        if device is not None or reason.value:
            return
        try:
            count = len(devices)
        except ValueError:
            return
        for i in range(count):
            info = devices[i]
            if info.get_serial() == serial:
                device = Device(locator, serial, cap.get_lib())
                return

    def on_state(_, state):
        nonlocal connected, lost
        value = getattr(state, "value", state)
        connected = value == 1
        if value != 1 and started:
            lost = True

    def on_res(_, packet):
        now = time.monotonic()
        for i in range(len(packet)):
            readings[packet.get_channel_name(i)] = (packet.get_value(i), now)

    def on_eeg(_, packet):
        nonlocal last_eeg
        last_eeg = time.monotonic()
        for ch, name in enumerate(names[:packet.get_channels_count()]):
            if name in raw:
                raw[name].extend(packet.get_raw_value(ch, i) for i in range(packet.get_samples_count()))


    def write_status(now):
        quality = {}
        if now - last_eeg < 2:
            for name, buf in raw.items():
                if len(buf) == buf.maxlen:
                    quality[name] = "ЭЭГ меняется" if max(buf) != min(buf) else "ЭЭГ стоит на одном уровне"
        ohms = {name: [v if math.isfinite(v) else None, ts] for name, (v, ts) in readings.items()}
        temp = state_path.with_suffix(".tmp")
        temp.write_text(json.dumps(dict(tick=now, ohms=ohms, quality=quality), allow_nan=False))
        temp.replace(state_path)

    loc.set_on_devices_list(on_list)
    try:
        loc.request_devices(DeviceType.Any, 15)
        deadline = time.monotonic() + 20
        while device is None and time.monotonic() < deadline and not stopping:
            loc.update()
            time.sleep(.02)
        if device is None or stopping:
            return
        device.set_on_connection_status_changed(on_state)
        device.set_on_resistances(on_res)
        device.set_on_eeg(on_eeg)
        device.connect(False)
        deadline = time.monotonic() + 40
        while not connected and time.monotonic() < deadline and not stopping:
            loc.update()
            time.sleep(.02)
        if not connected or stopping:
            return
        channels = device.get_channel_names()
        names = [channels.get_name_by_index(i) for i in range(len(channels))]
        device.start()
        started = True
        print("Поток запущен:", names, flush=True)
        last_write = 0
        while not stopping and not lost:
            loc.update()
            now = time.monotonic()
            if now - last_write >= .4:
                write_status(now)
                last_write = now
            time.sleep(.02)
    finally:
        if device is not None:
            try:
                if started and connected:
                    device.stop()
            finally:
                try:
                    if connected:
                        device.disconnect()
                finally:
                    device.release()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--read"]:
        read_device(os.environ["CAPSULE_SERIAL"], Path(sys.argv[2]))
    else:
        main()
