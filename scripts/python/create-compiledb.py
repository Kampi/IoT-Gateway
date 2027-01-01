#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2027 Daniel Kampert
"""Create compile_commands.json for clangd in the PlatformIO projects of the firmware.

Runs 'pio run -t compiledb' and adds the system include paths of the ESP32 compiler, because clangd doesn't know the
compiler. Run it again after a change of the components or of the platform version.

Usage:
    scripts/python/create-compiledb.py                              # all projects
    scripts/python/create-compiledb.py firmware/device/ESP32_BLE    # only some projects
"""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = [
    "firmware/ESP32-C3",
    "firmware/device/ESP32_LoRa",
    "firmware/device/ESP32_BLE",
    "firmware/device/ESP32_ESPNOW",
]
PLATFORMIO = Path(os.environ.get("PLATFORMIO_CORE_DIR", Path.home() / ".platformio"))


def get_includes(compiler, options, language):
    """Ask the compiler for its include paths. The paths of GCC itself are left out, clangd has its own ones."""
    path = next(PLATFORMIO.glob(f"packages/*/bin/{Path(compiler).name}"))
    result = subprocess.run(
        [path, *options, "-E", "-v", "-x", language, os.devnull],
        env={**os.environ, "LC_ALL": "C"},
        capture_output=True,
        text=True,
        check=True,
    )
    lines = result.stderr.split("#include <...> search starts here:\n")[1].split("End of search list.")[0]
    paths = [os.path.realpath(line.strip()) for line in lines.splitlines()]
    return [item for item in dict.fromkeys(paths) if "/lib/gcc/" not in item]


def create(project):
    """Create the database of one project."""
    pio = shutil.which("pio") or PLATFORMIO / "penv/bin/pio"
    lock = project / "dependencies.lock"
    lock_content = lock.read_bytes() if lock.exists() else None
    try:
        subprocess.run([pio, "run", "-t", "compiledb"], cwd=project, capture_output=True, text=True, check=True)
    finally:
        # ESP-IDF writes a new hash on each machine
        if lock_content is not None:
            lock.write_bytes(lock_content)

    database = project / "compile_commands.json"
    entries = json.loads(database.read_text(encoding="utf-8"))
    cache = {}
    for entry in entries:
        language = {".c": "c", ".cpp": "c++"}.get(Path(entry["file"]).suffix)
        if language is None:
            continue
        command = shlex.split(entry["command"])
        # The C library is selected by the response files of ESP-IDF
        key = (command[0], tuple(item for item in command if item.startswith("@")), language)
        if key not in cache:
            cache[key] = "".join(f" -isystem {shlex.quote(item)}" for item in get_includes(*key))
        entry["command"] += cache[key]
    database.write_text(json.dumps(entries, indent=4), encoding="utf-8")
    return len(entries)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("projects", nargs="*", type=Path, help="Directories of the projects (default: all)")
    args = parser.parse_args()
    projects = [path.resolve() for path in args.projects] or [ROOT / path for path in PROJECTS]

    failed = False
    with ThreadPoolExecutor() as executor:
        for project, future in [(project, executor.submit(create, project)) for project in projects]:
            try:
                print(f"{project.name}: {future.result()} entries")
            except subprocess.CalledProcessError as error:
                failed = True
                print(f"{project.name}: failed\n{error.stdout}\n{error.stderr}", file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
