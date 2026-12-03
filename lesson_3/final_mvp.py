import argparse
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lesson_2.sdk import capsule_library


def main():
    parser = argparse.ArgumentParser(description="Управление машинкой по альфа-ритму")
    parser.add_argument("--serial", help="Серийный номер повязки")
    parser.add_argument("--car-id", help="Идентификатор машинки из поиска Bluetooth")
    args = parser.parse_args()

    try:
        capsule_library()
    except OSError as error:
        parser.exit(1, f"{error}\n")

    # Keep --help and the SDK error available before importing the controller.
    from lesson_2.control import main as open_window
    open_window(serial=args.serial, car_id=args.car_id)


if __name__ == "__main__":
    main()
