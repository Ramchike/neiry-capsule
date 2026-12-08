"""Scan for Capsule devices and print their serials and names.

Run: .venv/bin/python -Bu tools/scan.py [seconds]
Helps confirm which headband is actually advertising before connecting.
"""
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from CapsuleSDK.Capsule import Capsule, Capsule_Log_Level
from CapsuleSDK.DeviceLocator import DeviceLocator
from CapsuleSDK.DeviceType import DeviceType

seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 15


def on_devices(locator, devices, fail_reason):
    try:
        count = len(devices)
    except ValueError:
        count = 0
    if count == 0:
        print("Устройств не найдено. Причина:", fail_reason.value, flush=True)
        return
    for i in range(count):
        info = devices[i]
        print(f"Найдено: {info.get_name()} | serial={info.get_serial()}", flush=True)


def main():
    cap = Capsule(str(ROOT / "CapsuleSDK/libCapsuleClient.dylib"))
    cap.set_log_level(Capsule_Log_Level.Error)
    loc = DeviceLocator(cap.get_lib())
    loc.set_on_devices_list(on_devices)
    print(f"Сканирую {seconds} c...", flush=True)
    loc.request_devices(DeviceType.Any, seconds)
    deadline = time.monotonic() + seconds + 3
    while time.monotonic() < deadline:
        loc.update()
        time.sleep(0.02)
    print("Скан завершён", flush=True)


if __name__ == "__main__":
    main()