#!/bin/bash
cd -- "$(dirname -- "$0")" || exit 1

for python in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    if "$python" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
        "$python" start.py "$@"
        result=$?
        if [[ "$result" != 0 ]]; then
            read -r -p "Нажмите Enter, чтобы закрыть окно. "
        fi
        exit "$result"
    fi
done

echo "Установите Python 3.11 или новее."
read -r -p "Нажмите Enter, чтобы закрыть окно. "
exit 1
