#!/usr/bin/env python3
"""Run all *.test.py hook test suites in this directory."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    tests = sorted(HERE.glob("*.test.py"))
    if not tests:
        print("No hook tests found.")
        return 1
    failed = 0
    for test in tests:
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(test)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode != 0:
            failed += 1
            print(f"FAIL: {test.name}\n{proc.stdout}{proc.stderr}")
        else:
            print(proc.stdout.strip())
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
