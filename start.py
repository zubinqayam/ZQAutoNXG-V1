#!/usr/bin/env python3
# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Set the app up the first time, then start it.

'Start ZQAutoNXG.bat' runs this on Windows. On a Mac or Linux computer, run
'python3 start.py'. It uses only what comes with Python, and puts everything it
installs in the '.venv' folder next to it.
"""

import os
import subprocess
import sys
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = HERE / ".venv"
NEEDED = HERE / "requirements.txt"
DONE = HOME / "installed.txt"


def python_inside() -> Path:
    return HOME / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def works(python: Path) -> bool:
    if not python.exists():
        return False
    test = [str(python), "-c", "import fastapi, uvicorn, prometheus_client"]
    return subprocess.run(test, capture_output=True, check=False).returncode == 0


def set_up() -> None:
    wanted = NEEDED.read_text(encoding="utf-8")
    if DONE.exists() and DONE.read_text(encoding="utf-8") == wanted:
        if works(python_inside()):
            return
    print("  Getting ZQAutoNXG ready. This happens once and can take a few minutes.\n")
    venv.create(HOME, with_pip=True, clear=True)
    install = [str(python_inside()), "-m", "pip", "install", "--quiet"]
    install += ["--disable-pip-version-check", "-r", str(NEEDED)]
    if subprocess.run(install, check=False).returncode != 0:
        raise SystemExit(
            "\n  The parts it needs could not be downloaded.\n"
            "  Check your internet connection, then start it again."
        )
    DONE.write_text(wanted, encoding="utf-8")


def main() -> int:
    if sys.version_info < (3, 11):
        raise SystemExit("  ZQAutoNXG needs Python 3.11 or newer.")
    try:
        set_up()
    except OSError as error:
        raise SystemExit(
            f"\n  This folder could not be used: {error}\n"
            "  Move the ZQAutoNXG folder to your Documents, then start it again."
        ) from error
    run = [str(python_inside()), "-m", "zqautonxg", *sys.argv[1:]]
    try:
        return subprocess.run(run, cwd=HERE, check=False).returncode
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
