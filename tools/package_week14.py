import argparse
from io import BytesIO
from pathlib import Path
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
COURSE = ROOT / "course" / "upstream"
COURSE_COMMIT = "4b3316f9ad66661e5da68f67da5a3e452dba278f"
COURSE_FILES = (
    "CapsuleSDK",
    "lesson_3/main_car.py",
    "lesson_3/MX1508.py",
    "lesson_3/aioble",
)
FILES = (
    "README.md",
    "requirements.txt",
    "Start.command",
    "Start.bat",
    "start.py",
    "launcher.py",
    "dashboard/index.html",
    "dashboard/style.css",
    "dashboard/app.js",
    "lesson_2/calibration.py",
    "lesson_2/control.py",
    "lesson_2/dashboard.py",
    "lesson_2/model.py",
    "lesson_2/sdk.py",
    "lesson_2/session.py",
    "lesson_3/bluetooth_car.py",
    "lesson_3/final_mvp.py",
)


def main():
    parser = argparse.ArgumentParser(description="Собрать проект недели 14 с учебным SDK и прошивкой")
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        course_zip = subprocess.check_output(
            ["git", "-C", str(COURSE), "archive", "--format=zip", COURSE_COMMIT, "--", *COURSE_FILES],
        )
    except (OSError, subprocess.CalledProcessError):
        parser.exit(1, f"Нужен репозиторий курса в {COURSE} с коммитом {COURSE_COMMIT}.\n")

    with ZipFile(args.archive, "x", ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(ROOT / name, name)
        with ZipFile(BytesIO(course_zip)) as course:
            for entry in course.infolist():
                if entry.is_dir():
                    continue
                name = entry.filename
                if name == "lesson_3/main_car.py":
                    name = "firmware/main.py"
                elif name.startswith("lesson_3/"):
                    name = "firmware/" + name.removeprefix("lesson_3/")
                archive.writestr(name, course.read(entry))


if __name__ == "__main__":
    main()
