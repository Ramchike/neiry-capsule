from collections import deque
from contextlib import ExitStack
from pathlib import Path
import json
import os
import sys
import threading
import time

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from CapsuleSDK.Capsule import Capsule, Capsule_Log_Level
from CapsuleSDK.Device import Device, Device_Connection_Status
from CapsuleSDK.DeviceLocator import DeviceLocator
from CapsuleSDK.DeviceType import DeviceType
from lesson_2.car import Car, Decision
from lesson_2.model import features, predict
from lesson_2.session import LessonSession


GUIDED = os.getenv("CAPSULE_GUIDED") == "1"
session = None
controller = None
model = None
decision = None
quality = None
last_psd_timestamp = None

DEVICE_TYPE = {"band": DeviceType.Band, "noise": DeviceType.Noise}[os.getenv("CAPSULE_DEVICE", "band")]
BIPOLAR_CHANNELS = False
TARGET_SERIAL = os.getenv("CAPSULE_SERIAL")
EEG_SECONDS = 5
PSD_MAX_HZ = 40
ALPHA_LOW_HZ = 8
ALPHA_HIGH_HZ = 13
ALPHA_HISTORY_SECONDS = 20
ALPHA_THRESHOLD = float(os.getenv("CAPSULE_ALPHA_THRESHOLD", "6e-12"))
PROGRESS_STEP_UP = 2
PROGRESS_STEP_DOWN = 1
UPDATE_MS = 100

locator = None
device = None
channel_names = []
eeg_buffers = []
sample_rate = 250.0
psd_frequencies = np.array([])
psd_values = []
alpha_times = deque()
alpha_values = deque()
progress = 0.0
recording_started_at = 0.0
device_found = threading.Event()
device_connected = threading.Event()


def on_devices(current_locator, devices, fail_reason):
    global device

    if device_found.is_set():
        return
    if len(devices) == 0:
        print("Capsule не найдена. Причина:", fail_reason.value)
        return

    for index in range(len(devices)):
        info = devices[index]
        serial = info.get_serial()
        if TARGET_SERIAL is None or serial == TARGET_SERIAL:
            print(f"Выбрано устройство {info.get_name()} | {serial}")
            device = Device(current_locator, serial, current_locator.get_lib())
            device_found.set()
            return
    print("Устройство с указанным серийным номером не найдено")


def on_connection(_device, status):
    value = status.value if hasattr(status, "value") else status
    names = {
        Device_Connection_Status.Device_ConnectionState_Disconnected: "отключено",
        Device_Connection_Status.Device_ConnectionState_Connected: "подключено",
        Device_Connection_Status.Device_ConnectionState_UnsupportedConnection: "не поддерживается",
    }
    print("Статус подключения:", names.get(value, value))

    if value == Device_Connection_Status.Device_ConnectionState_Connected:
        device_connected.set()
    if hasattr(quality, "connection_changed"):
        quality.connection_changed(value == Device_Connection_Status.Device_ConnectionState_Connected)


def on_resistances(_device, packet):
    if quality is not None:
        quality.record_resistances(packet)


def on_eeg(_device, eeg):
    for sample_index in range(eeg.get_samples_count()):
        processed = [eeg.get_processed_value(ch, sample_index) for ch in range(eeg.get_channels_count())]
        for buffer, value in zip(eeg_buffers, processed, strict=True):
            buffer.append(value)
        if quality is not None:
            quality.record_eeg(eeg, sample_index, processed)


def calculate_alpha_power(frequencies, spectra):
    alpha_mask = (
        (frequencies >= ALPHA_LOW_HZ)
        & (frequencies <= ALPHA_HIGH_HZ)
    )

    if np.count_nonzero(alpha_mask) < 2:
        return 0.0

    channel_powers = [
        np.trapezoid(spectrum[alpha_mask], frequencies[alpha_mask])
        for spectrum in spectra
    ]
    return float(np.mean(channel_powers))


def on_psd(_device, psd):
    global psd_frequencies, psd_values, progress, last_psd_timestamp

    frequencies_count = psd.get_frequencies_count()
    psd_frequencies = np.array([
        psd.get_frequency(index)
        for index in range(frequencies_count)
    ])
    psd_values = [
        np.array([
            psd.get_psd(channel_index, frequency_index)
            for frequency_index in range(frequencies_count)
        ])
        for channel_index in range(psd.get_channels_count())
    ]

    if controller is not None:
        timestamp = psd.get_timestamp()
        if last_psd_timestamp is not None and timestamp <= last_psd_timestamp:
            controller.set(decision.command(False, False, time.monotonic()))
            return
        last_psd_timestamp = timestamp
        good = quality.contact_ok()
        try:
            closed = predict(model, features(psd_frequencies, psd_values)) == 1
        except ValueError:
            closed, good = False, False
        controller.set(decision.command(closed, good, time.monotonic()))
    alpha_power = calculate_alpha_power(psd_frequencies, psd_values)
    elapsed = time.monotonic() - recording_started_at
    alpha_times.append(elapsed)
    alpha_values.append(alpha_power)

    while alpha_times and elapsed - alpha_times[0] > ALPHA_HISTORY_SECONDS:
        alpha_times.popleft()
        alpha_values.popleft()

    active_session = session or getattr(quality, "recording", None)
    threshold = active_session.threshold if active_session else ALPHA_THRESHOLD
    scoring = active_session is None or active_session.done or active_session.label.startswith("test_")
    if scoring and threshold is not None:
        step = PROGRESS_STEP_UP if alpha_power >= threshold else -PROGRESS_STEP_DOWN
        progress = float(np.clip(progress + step, 0, 100))
    if quality is not None:
        quality.record_psd(psd.get_timestamp(), psd_frequencies, psd_values, alpha_power,
                           progress if scoring else None)


def wait_for(event, timeout):
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        locator.update()
        if event.is_set():
            return True
        time.sleep(0.02)

    return False


def prepare_eeg_buffers():
    global channel_names, eeg_buffers, sample_rate

    channels = device.get_channel_names()
    channel_names = [
        channels.get_name_by_index(index)
        for index in range(len(channels))
    ]
    sample_rate = device.get_eeg_sample_rate()
    buffer_size = int(sample_rate * EEG_SECONDS)
    eeg_buffers = [deque(maxlen=buffer_size) for _ in channel_names]

    print("Частота дискретизации:", sample_rate, "Гц")
    print("Каналы:", ", ".join(channel_names))
    if not GUIDED:
        print("Порог альфа-мощности:", ALPHA_THRESHOLD, "В²")


def make_interface(interaction=None):
    if interaction is not None and interaction.exam:
        return make_exam_interface(interaction)
    figure, axes = plt.subplots(
        4,
        1,
        figsize=(11, 11),
        gridspec_kw={"height_ratios": [2, 2, 1.4, 0.6]},
    )
    eeg_axis, psd_axis, alpha_axis, progress_axis = axes
    eeg_lines = [eeg_axis.plot([], [], label=name)[0] for name in channel_names]
    psd_lines = [psd_axis.plot([], [], label=name)[0] for name in channel_names]
    alpha_line = alpha_axis.plot([], [], color="#4C78A8", linewidth=2)[0]
    alpha_text = alpha_axis.text(0.99, 0.92, "", ha="right", transform=alpha_axis.transAxes)
    progress_bar = progress_axis.barh(0, 0, color="#4C78A8", height=0.55)[0]
    progress_text = progress_axis.text(50, 0, "0 %", ha="center", va="center")

    eeg_axis.set_title("ЭЭГ")
    eeg_axis.set_xlabel("Время, с")
    eeg_axis.set_ylabel("Амплитуда, В")
    eeg_axis.set_xlim(-EEG_SECONDS, 0)
    eeg_axis.grid(alpha=0.2)
    eeg_axis.legend(loc="upper left", ncols=2)

    psd_axis.set_title("Спектральная плотность мощности")
    psd_axis.set_xlabel("Частота, Гц")
    psd_axis.set_ylabel("PSD, В²/Гц")
    psd_axis.set_xlim(0, PSD_MAX_HZ)
    psd_axis.set_yscale("log")
    psd_axis.set_ylim(1e-15, 1e-6)
    psd_axis.axvspan(ALPHA_LOW_HZ, ALPHA_HIGH_HZ, color="#F2CF5B", alpha=0.25)
    psd_axis.grid(alpha=0.2)
    psd_axis.legend(loc="upper right", ncols=2)

    alpha_axis.set_title("Средняя мощность альфа-ритма")
    alpha_axis.set_xlabel("Время, с")
    alpha_axis.set_ylabel("Мощность, В²")
    alpha_axis.set_xlim(0, ALPHA_HISTORY_SECONDS)
    threshold_line = alpha_axis.axhline(
        ALPHA_THRESHOLD,
        color="#E45756",
        linestyle="--",
        label="Порог",
    )
    alpha_axis.grid(alpha=0.2)
    alpha_axis.legend(loc="upper left")

    progress_axis.set_title("Прогресс")
    progress_axis.set_xlim(0, 100)
    progress_axis.set_ylim(-0.5, 0.5)
    progress_axis.set_yticks([])
    progress_axis.grid(axis="x", alpha=0.2)
    figure.tight_layout()

    if controller is not None:
        drive_prompt = figure.suptitle("Модель подключена. Ждем хороший контакт.", fontsize=12)
        figure.subplots_adjust(top=0.92)

    if session is not None:
        prompt = figure.suptitle(session.message(), fontsize=12)
        figure.subplots_adjust(top=0.92)
        threshold_line.set_visible(False)

        def key_pressed(event):
            if event.key == "enter":
                session.begin_block()

        figure.canvas.mpl_connect("key_press_event", key_pressed)

    if interaction is not None:
        interaction.attach(figure)

    def update(_frame):
        global progress
        locator.update()
        if interaction is not None:
            interaction.tick()
            active_session = interaction.recording
            threshold = active_session.threshold if active_session else ALPHA_THRESHOLD
            threshold_line.set_visible(threshold is not None)
            if threshold is None:
                progress = 50
            if threshold is not None:
                threshold_line.set_ydata([threshold, threshold])
        if controller is not None:
            mode = "МАШИНКА" if controller.live else "БЕЗ МОТОРОВ"
            drive_prompt.set_text(f"{mode}. Команда: {controller.command}. Контакт: {quality.contact_ok()}")
        if session is not None:
            session.tick()
            prompt.set_text(session.message())
            if session.threshold is not None:
                threshold_line.set_ydata([session.threshold, session.threshold])
                threshold_line.set_visible(True)

        for line, buffer in zip(eeg_lines, eeg_buffers):
            values = np.asarray(buffer)
            times = np.arange(-len(values), 0) / sample_rate
            line.set_data(times, values)

        eeg_axis.relim()
        eeg_axis.autoscale_view(scalex=False, scaley=True)

        for line, values in zip(psd_lines, psd_values):
            positive_values = np.maximum(values, np.finfo(float).tiny)
            line.set_data(psd_frequencies, positive_values)

        if psd_values:
            psd_axis.relim()
            psd_axis.autoscale_view(scalex=False, scaley=True)

        if alpha_values:
            times = np.asarray(alpha_times)
            values = np.asarray(alpha_values)
            alpha_line.set_data(times, values)
            alpha_text.set_text(f"{values[-1]:.3e} В²")
            alpha_axis.set_xlim(
                max(0, times[-1] - ALPHA_HISTORY_SECONDS),
                max(ALPHA_HISTORY_SECONDS, times[-1]),
            )
            alpha_axis.relim()
            alpha_axis.autoscale_view(scalex=False, scaley=True)

            active_session = session or getattr(interaction, "recording", None)
            threshold = active_session.threshold if active_session else ALPHA_THRESHOLD
            active = threshold is not None and values[-1] >= threshold
            progress_bar.set_color("#54A24B" if active else "#4C78A8")

        progress_bar.set_width(progress)
        progress_text.set_text(f"{progress:.0f} %")
        return eeg_lines + psd_lines + [
            alpha_line,
            alpha_text,
            progress_bar,
            progress_text,
        ]

    animation = FuncAnimation(
        figure,
        update,
        interval=UPDATE_MS,
        blit=False,
        cache_frame_data=False,
    )
    return figure, animation


def make_exam_interface(interaction):
    figure = plt.figure(figsize=(10, 4), facecolor="#f7f8fa")
    interaction.attach(figure)

    def update(_frame):
        locator.update()
        interaction.tick()
        return []

    animation = FuncAnimation(figure, update, interval=100, blit=False, cache_frame_data=False)
    return figure, animation


def checked(callback):
    def handle(*args):
        if session is None or session.error or session.done:
            return
        try:
            callback(*args)
        except Exception as exc:
            session.error = str(exc) or type(exc).__name__
            print("Ошибка записи:", repr(exc))
    return handle


def main():
    with ExitStack() as files:
        run_device(files)
    if session is not None and session.error:
        raise RuntimeError(session.error)


def run_device(files, interaction=None, *, serial=None):
    global locator, recording_started_at, session, progress, quality, model, controller, decision, TARGET_SERIAL

    TARGET_SERIAL = serial or os.getenv("CAPSULE_SERIAL")

    library = "CapsuleClient.dll" if sys.platform.startswith("win") else "libCapsuleClient.dylib"
    capsule = Capsule(str(ROOT / "CapsuleSDK" / library))
    capsule.set_log_level(Capsule_Log_Level.Error)

    print("Ищем...")
    search_type = DEVICE_TYPE
    if interaction is not None and DEVICE_TYPE == DeviceType.Band and TARGET_SERIAL:
        search_type = DeviceType.Any
    discovery_attempts = 6 if interaction is not None and interaction.exam else 1
    for attempt in range(discovery_attempts):
        locator = DeviceLocator(capsule.get_lib())
        locator.set_on_devices_list(on_devices)
        locator.request_devices(search_type, 15)
        if wait_for(device_found, 20):
            break
        if attempt + 1 < discovery_attempts:
            print(f"Повязка {TARGET_SERIAL} пока не найдена. Повторяем поиск.")
    else:
        raise RuntimeError("Не удалось найти устройство")

    device.set_on_connection_status_changed(on_connection)
    device.set_on_resistances(checked(on_resistances) if GUIDED and interaction is None else on_resistances)
    device.set_on_eeg(checked(on_eeg) if GUIDED and interaction is None else on_eeg)
    device.set_on_psd(checked(on_psd) if GUIDED and interaction is None else on_psd)

    try:
        device.connect(bipolarChannels=BIPOLAR_CHANNELS)
        if not wait_for(device_connected, 40):
            raise RuntimeError("Не удалось подключиться")

        prepare_eeg_buffers()
        if GUIDED and interaction is None:
            session = LessonSession(ROOT / "recordings", channel_names, sample_rate,
                                    os.getenv("CAPSULE_DEVICE", "band"), files)
            files.callback(session.finish)
            progress = 50
        quality = session
        if interaction is not None:
            interaction.configure(channel_names, sample_rate)
            quality = interaction
        elif os.getenv("CAPSULE_MODEL"):
            if os.getenv("CAPSULE_DEVICE", "band") != "band":
                raise RuntimeError("Запуск модели разрешен только с физической повязкой")
            model = json.loads(Path(os.environ["CAPSULE_MODEL"]).read_text())
            if model["channels"] != channel_names or not model.get("ready_for_pilot") or model.get("device") != "band":
                raise RuntimeError("Модель не прошла проверку или каналы не совпадают")
            quality = LessonSession(ROOT / "recordings", channel_names, sample_rate,
                                    os.getenv("CAPSULE_DEVICE", "band"), files)
            files.callback(quality.finish)
            controller = Car(os.getenv("CAPSULE_CAR_NAME"), os.getenv("CAPSULE_CAR_LIVE") == "1")
            files.callback(controller.close)
            decision = Decision()
        recording_started_at = time.monotonic()
        device.start()
        print("Поток запущен")

        try:
            _figure, _animation = make_interface(interaction)
            plt.show()
        finally:
            device.stop()
            print("Поток остановлен")
    finally:
        if device_connected.is_set():
            device.disconnect()
        device.release()


if __name__ == "__main__":
    main()
