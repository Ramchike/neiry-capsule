from pathlib import Path
import platform
import sys


ROOT = Path(__file__).resolve().parents[1]


def capsule_library():
    filename = {"darwin": "libCapsuleClient.dylib", "win32": "CapsuleClient.dll"}.get(sys.platform)
    if filename is None:
        raise OSError("Для повязки нужен macOS или Windows с учебным CapsuleSDK.")
    if sys.platform == "darwin" and platform.machine() != "arm64":
        raise OSError("Для учебной библиотеки нужен Mac с Apple Silicon и Python arm64.")
    if sys.platform == "win32" and (platform.machine().lower() not in ("amd64", "x86_64") or sys.maxsize < 2**32):
        raise OSError("Для учебной библиотеки нужен Python x64 на Windows.")
    path = ROOT / "CapsuleSDK" / filename
    if not path.is_file() or not (path.parent / "DeviceLocator.py").is_file():
        raise OSError(f"Положите папку CapsuleSDK с {filename} рядом с launcher.py.")
    return path
