# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "Reset control of the radio modules (LoRa, ESP32-C3, Zigbee, Thread, wM-Bus)"
DESCRIPTION = "Rev 2.0.0 powers all radio modules from the global 3.3 V \
rail, they cannot be switched off one at a time. The template unit \
module-reset@<name>.service releases a module from reset (after a reset \
pulse) for as long as it runs: pulled in by zigbee2mqtt.service (zigbee), \
otbr-agent.service (thread) and wmbusmeters.service (wmbus) via Requires=, \
LoRa and ESP32-C3 (USB) are released at boot. 'module-reset hold' keeps \
modules in reset (gateway-power-monitor on battery)."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI = " \
    file://module-reset \
    file://module-reset.conf \
    file://services/module-reset@.service \
"

S = "${WORKDIR}"

RDEPENDS:${PN} = "libgpiod-tools"

# Modules without a consumer service, released at boot: the USB devices
# enumerate and their services start from udev (lora-packet-forwarder)
GATEWAY_MODULES_AT_BOOT ?= "lora esp"

do_install() {
    install -d ${D}${libexecdir}/gateway-os
    install -m 0755 ${WORKDIR}/module-reset ${D}${libexecdir}/gateway-os/module-reset

    install -d ${D}${sysconfdir}/default
    install -m 0644 ${WORKDIR}/module-reset.conf ${D}${sysconfdir}/default/module-reset

    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${WORKDIR}/services/module-reset@.service ${D}${systemd_system_unitdir}/

    # The template has no [Install] section: link the boot instances directly
    install -d ${D}${sysconfdir}/systemd/system/multi-user.target.wants
    for module in ${GATEWAY_MODULES_AT_BOOT}; do
        ln -sf ${systemd_system_unitdir}/module-reset@.service \
            ${D}${sysconfdir}/systemd/system/multi-user.target.wants/module-reset@${module}.service
    done
}

FILES:${PN} = " \
    ${libexecdir}/gateway-os/module-reset \
    ${sysconfdir}/default/module-reset \
    ${systemd_system_unitdir}/module-reset@.service \
    ${sysconfdir}/systemd/system/multi-user.target.wants \
"

# GATEWAY_BOARD selects the unit (no-op on the CM4 IO Board)
PACKAGE_ARCH = "${MACHINE_ARCH}"
