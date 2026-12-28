# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "Z-Stack 3.x coordinator firmware for CC2652P and flash-cc2652p"
DESCRIPTION = "Pre-compiled Z-Stack 3.x coordinator firmware for TI CC2652P \
used with Zigbee2MQTT (launchpad build: UART on DIO12/13, ROM bootloader on \
DIO15 active low, RF switch on DIO28/29, like the RF-BM-2652P2I on the mainboard and the Sonoff \
ZBDongle-P). Flash on the gateway with 'flash-cc2652p' (cc2538-bsl over the \
UART of the module, bootloader entered via zigbee-boot / zigbee-reset)."
HOMEPAGE = "https://github.com/Koenkk/Z-Stack-firmware"
# MIT: flash-cc2652p and the changes of the Z-Stack-firmware project.
# The firmware itself is built from the TI SimpleLink CC13xx/CC26xx SDK
# 8.30.01.01: binaries may be passed on with this license text and for use
# with TI devices only, parts of the SDK are BSD-3-Clause
LICENSE = "MIT & TI-SimpleLink-SDK & BSD-3-Clause"
NO_GENERIC_LICENSE[TI-SimpleLink-SDK] = "LICENSE.TI-SimpleLink-SDK"
LIC_FILES_CHKSUM = " \
    file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302 \
    file://${COMMON_LICENSE_DIR}/BSD-3-Clause;md5=550794465ba0ec5312d6919e203a55f9 \
    file://LICENSE.TI-SimpleLink-SDK;md5=133c4f0a88d4b36cd5f45e4d5d3412fd \
"

FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI = " \
    https://github.com/Koenkk/Z-Stack-firmware/releases/download/Z-Stack_3.x.0_coordinator_20250321/CC1352P2_CC2652P_launchpad_coordinator_20250321.zip;subdir=firmware \
    file://flash-cc2652p \
    file://LICENSE.TI-SimpleLink-SDK;subdir=firmware \
"
SRC_URI[sha256sum] = "66f5d3d20c2ca5375133da6a47b959525e39d707736a4d1b01b44bd95b04273a"

S = "${WORKDIR}/firmware"

CC2652P_FW_DIR = "${datadir}/cc2652p"
CC2652P_FW = "${CC2652P_FW_DIR}/CC2652P_coordinator.hex"

# UART of the CC2652P (same as Zigbee2MQTT). The ROM bootloader detects the
# baud rate itself (auto baud).
# @USER_CONFIG: Serial device of the CC2652P for flash-cc2652p (ROM bootloader)
CC2652P_BSL_DEVICE ?= "/dev/zigbee"
# @USER_CONFIG: Baud rate of flash-cc2652p (ROM bootloader, auto baud up to 1.5 Mbaud)
CC2652P_BSL_BAUD ?= "500000"

RDEPENDS:${PN} = "python3-cc2538-bsl libgpiod-tools"

do_configure[noexec] = "1"
do_compile[noexec] = "1"

do_install() {
    install -d ${D}${CC2652P_FW_DIR}
    install -m 0644 ${S}/CC1352P2_CC2652P_launchpad_coordinator_20250321.hex ${D}${CC2652P_FW}

    install -d ${D}${bindir}
    sed -e 's|@CC2652P_FW@|${CC2652P_FW}|g' \
        -e 's|@CC2652P_BSL_DEVICE@|${CC2652P_BSL_DEVICE}|g' \
        -e 's|@CC2652P_BSL_BAUD@|${CC2652P_BSL_BAUD}|g' \
        -e 's|@GATEWAY_BOARD@|${GATEWAY_BOARD}|g' \
        ${WORKDIR}/flash-cc2652p > ${D}${bindir}/flash-cc2652p
    chmod 0755 ${D}${bindir}/flash-cc2652p
}

FILES:${PN} = "${CC2652P_FW_DIR} ${bindir}/flash-cc2652p"

# GATEWAY_BOARD selects how the bootloader is entered
PACKAGE_ARCH = "${MACHINE_ARCH}"
