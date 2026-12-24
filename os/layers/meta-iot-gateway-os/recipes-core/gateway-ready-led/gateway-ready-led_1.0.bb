# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "Ready LED LED901: on once the gateway has booted, off at shutdown"
DESCRIPTION = "LED901 is connected to LED_nACT of the CM4 (Linux LED ACT). \
The eMMC trigger is disabled in the devicetree and in config.txt, the \
service switches the LED on after multi-user.target. The firmware still uses \
it for its error patterns during boot."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://gateway-ready-led.service"

S = "${WORKDIR}"

inherit allarch systemd

SYSTEMD_SERVICE:${PN} = "gateway-ready-led.service"
SYSTEMD_AUTO_ENABLE:${PN} = "enable"

do_install() {
    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${WORKDIR}/gateway-ready-led.service ${D}${systemd_system_unitdir}/
}
