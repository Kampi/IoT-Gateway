# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "Mains/battery supervision with clean shutdown on battery"
DESCRIPTION = "Reads the TPS2121 power mux status (GPIO7, powermux-status) \
and the MAX17048 fuel gauge: on battery it holds all radio modules in reset, \
publishes the offline status and powers the gateway off after a short \
ride-through time. Reports the power source to gateway-telemetry (Home \
Assistant) and sends power events. Mainboard only."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = " \
    file://gateway-power-monitor.py \
    file://gateway-power-monitor.service \
    file://gateway-power-monitor.conf \
"

S = "${WORKDIR}"

inherit systemd

# @USER_CONFIG: Level of powermux-status (GPIO7) on battery (TPS2121 ST: 1 = battery, 0 = mains)
POWER_BATTERY_LEVEL ?= "1"
# @USER_CONFIG: Clean shutdown when the gateway runs on battery and the battery is at or below this charge in %
POWER_SHUTDOWN_PERCENT ?= "10"
# The battery is only for a clean shutdown (README "Battery"). Size the
# ride-through with the measured shutdown time: delay + shutdown must fit
# into the hold-up energy of the cell.
# @USER_CONFIG: Ride-through time for mains dropouts: clean shutdown after this many seconds on battery (0 = only at POWER_SHUTDOWN_PERCENT)
POWER_SHUTDOWN_DELAY ?= "5"
# lora-packet-forwarder is not listed: it is bound to /dev/lora (BindsTo=),
# stops when the RAK5146 is held in reset and is started again by udev.
# @USER_CONFIG: Services of the radio modules, stopped on battery and started again when mains returns in time
POWER_MODULE_SERVICES ?= "zigbee2mqtt.service otbr-agent.service wmbusmeters.service"

# @USER_CONFIG: sysfs attribute that switches the USB-A port X1701 off on battery (port 2 of the hub, empty = never)
POWER_USB_PORT ?= "/sys/bus/usb/devices/${GATEWAY_USB_HUB}:1.0/${GATEWAY_USB_HUB}-port2/disable"

RDEPENDS:${PN} = "python3-core python3-json python3-logging python3-shell libgpiod-tools mosquitto-clients gateway-module-reset"

SYSTEMD_SERVICE:${PN} = "gateway-power-monitor.service"
SYSTEMD_AUTO_ENABLE:${PN} = "enable"
# CM4 IO Board dev setup: no TPS2121, powermux-status floats (pull-up = "battery")
SYSTEMD_AUTO_ENABLE:${PN}:board-cm4io = "disable"

do_install() {
    install -d ${D}${libexecdir}/gateway-os
    install -m 0755 ${WORKDIR}/gateway-power-monitor.py ${D}${libexecdir}/gateway-os/

    install -d ${D}${sysconfdir}/default
    sed -e 's|@POWER_BATTERY_LEVEL@|${POWER_BATTERY_LEVEL}|g' \
        -e 's|@POWER_SHUTDOWN_PERCENT@|${POWER_SHUTDOWN_PERCENT}|g' \
        -e 's|@POWER_SHUTDOWN_DELAY@|${POWER_SHUTDOWN_DELAY}|g' \
        -e 's|@POWER_MODULE_SERVICES@|${POWER_MODULE_SERVICES}|g' \
        -e 's|@POWER_USB_PORT@|${POWER_USB_PORT}|g' \
        ${WORKDIR}/gateway-power-monitor.conf > ${D}${sysconfdir}/default/gateway-power-monitor
    chmod 0644 ${D}${sysconfdir}/default/gateway-power-monitor

    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${WORKDIR}/gateway-power-monitor.service ${D}${systemd_system_unitdir}/
}

# GATEWAY_BOARD selects whether the service is enabled
PACKAGE_ARCH = "${MACHINE_ARCH}"

# Common MQTT broker login (/etc/default/gateway-mqtt, mqtt-login)
RDEPENDS:${PN} += "gateway-mqtt"
