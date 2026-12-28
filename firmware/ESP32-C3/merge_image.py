# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 Daniel Kampert

# Merges bootloader, partition table and application into espnow-bridge.bin
# (written to offset 0 by flash-espnow on the gateway).
Import("env")

OUTPUT = "$BUILD_DIR/espnow-bridge.bin"


def merge(source, target, env):
    images = [item for pair in env.get("FLASH_EXTRA_IMAGES", []) for item in map(str, pair)]
    # $OBJCOPY is the esptool of the PlatformIO platform
    cmd = [
        '"$OBJCOPY"',
        "--chip",
        "esp32c3",
        "merge-bin",
        "-o",
        OUTPUT,
        "--flash-mode",
        "dio",
        "--flash-freq",
        "80m",
        "--flash-size",
        "4MB",
        *images,
        env.subst("$ESP32_APP_OFFSET"),
        "$BUILD_DIR/${PROGNAME}.bin",
    ]
    return env.Execute(" ".join(cmd))


env.AddPostAction("$BUILD_DIR/${PROGNAME}.bin", merge)
