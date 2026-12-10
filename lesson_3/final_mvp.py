import argparse
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description="Управление машинкой по альфа-ритму")
    parser.add_argument("--serial", help="Серийный номер повязки")
    parser.add_argument("--car-id", help="Идентификатор машинки из поиска Bluetooth")
    args = parser.parse_args()

    sys.path.insert(0, str(ROOT))
    from lesson_2.sdk import capsule_library
    try:
        capsule_library()
    except OSError as error:
        parser.exit(1, f"{error}\n")

    import matplotlib.pyplot as plt
    from lesson_2.control import App

    app = App(use_bleak=True, serial=args.serial, car_id=args.car_id)
    if args.serial or args.car_id:
        app.scan(None)
    plt.show()


if __name__ == "__main__":
    main()
