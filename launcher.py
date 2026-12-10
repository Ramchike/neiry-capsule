import argparse

from lesson_2.sdk import capsule_library


def main():
    parser = argparse.ArgumentParser(description="Окно управления Neiry Car")
    parser.add_argument("--serial", help="Серийный номер повязки")
    parser.add_argument("--car-id", help="Идентификатор машинки из поиска Bluetooth")
    args = parser.parse_args()
    try:
        capsule_library()
    except OSError as error:
        parser.exit(1, f"{error}\n")

    # Check the SDK before importing the controller and its native bindings.
    from lesson_2.dashboard import main as open_dashboard
    open_dashboard(serial=args.serial, car_id=args.car_id)


if __name__ == "__main__":
    main()
