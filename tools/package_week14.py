import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "README.md",
    "requirements.txt",
    "launcher.py",
    "dashboard/index.html",
    "dashboard/style.css",
    "dashboard/app.js",
    "lesson_2/calibration.py",
    "lesson_2/car.py",
    "lesson_2/control.py",
    "lesson_2/dashboard.py",
    "lesson_2/eeg_progressbar_control.py",
    "lesson_2/model.py",
    "lesson_2/sdk.py",
    "lesson_2/session.py",
    "lesson_3/bluetooth_car.py",
    "lesson_3/final_mvp.py",
)


def main():
    parser = argparse.ArgumentParser(description="Собрать исходники для сдачи недели 14")
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    files = [(name, (ROOT / name).read_bytes()) for name in FILES]
    with ZipFile(args.archive, "x", ZIP_DEFLATED) as archive:
        for name, content in files:
            archive.writestr(name, content)


if __name__ == "__main__":
    main()
