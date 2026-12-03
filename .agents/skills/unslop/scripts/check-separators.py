#!/usr/bin/env python3
"""Check generated copy and UI templates for decorative separators."""
import re
import sys
from pathlib import Path

FORBIDDEN = re.compile(
    r"[\u00b7\u2022]|(?:^|[\s\"'«])(?:[A-DА-Д])\s*[.\u2013\u2014:]\s+(?=[A-Za-zА-Яа-яЁё])"
)

def check(name, text):
    errors = 0
    for line_number, line in enumerate(text.splitlines(), 1):
        for match in FORBIDDEN.finditer(line):
            print(f"{name}:{line_number}:{match.start()+1}: decorative separator {match.group(0)!r}")
            errors += 1
    return errors

if __name__ == "__main__":
    files = [Path(name) for name in sys.argv[1:]]
    if files:
        errors = sum(check(str(path), path.read_text()) for path in files)
    else:
        errors = check("stdin", sys.stdin.read())
    sys.exit(bool(errors))
