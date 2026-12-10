from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]


def capsule_library():
    filename = {"darwin": "libCapsuleClient.dylib", "win32": "CapsuleClient.dll"}.get(sys.platform)
    if filename is None:
        raise OSError("Для повязки нужен macOS или Windows с учебным CapsuleSDK.")
    path = ROOT / "CapsuleSDK" / filename
    if not path.is_file() or not (path.parent / "DeviceLocator.py").is_file():
        raise OSError(f"Положите папку CapsuleSDK с {filename} рядом с launcher.py.")
    return path
