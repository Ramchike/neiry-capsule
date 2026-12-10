import os
from pathlib import Path
import subprocess
import sys

from lesson_2.sdk import capsule_library


ROOT = Path(__file__).resolve().parent


def prepare_python(root):
    environment = root / ".venv"
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    requirements = root / "requirements.txt"
    installed = environment / ".neiry-requirements"
    expected = requirements.read_bytes()
    if not python.is_file() or not installed.is_file() or installed.read_bytes() != expected:
        print("Готовим Python-зависимости. Для первого запуска нужен интернет.", flush=True)
        subprocess.run([sys.executable, "-m", "venv", str(environment)], check=True)
        subprocess.run([str(python), "-m", "pip", "install", "-r", str(requirements)], check=True)
        installed.write_bytes(expected)
    return python


def main():
    if sys.version_info < (3, 11):
        sys.exit("Установите Python 3.11 или новее.")
    try:
        capsule_library()
        python = prepare_python(ROOT)
    except OSError as error:
        sys.exit(str(error))
    except subprocess.CalledProcessError:
        sys.exit("Не удалось поставить зависимости. Проверьте интернет и запустите еще раз.")
    return subprocess.call([str(python), str(ROOT / "launcher.py"), *sys.argv[1:]], cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
