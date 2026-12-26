# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "GPIO header to MQTT / Home Assistant"
DESCRIPTION = "Makes the lines of the GPIO header (gpio-num0..7, PCF8574A \
expander) switches or binary sensors in Home Assistant (MQTT discovery). \
Settings in /etc/default/gateway-io."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = " \
    file://gateway-io.py \
    file://gateway-io.conf \
    file://gateway-io.service \
"

S = "${WORKDIR}"

inherit systemd

# @USER_CONFIG: MQTT broker host for the GPIO bridge (empty = same as gateway-telemetry, TELEMETRY_MQTT_HOST)
GATEWAY_IO_MQTT_HOST ?= ""
# @USER_CONFIG: Name of the I/O device in Home Assistant (GPIO header)
GATEWAY_IO_DEVICE_NAME ?= "IoT-Gateway (I/O)"
# @USER_CONFIG: GPIO header lines as Home Assistant entities, "<line>=switch|binary_sensor|off[,inverted][,on]" space separated (empty = none)
GATEWAY_IO_GPIO_CONFIG ?= "gpio-num0=binary_sensor gpio-num1=binary_sensor gpio-num2=binary_sensor gpio-num3=binary_sensor gpio-num4=binary_sensor gpio-num5=binary_sensor gpio-num6=binary_sensor gpio-num7=binary_sensor"
# CM4 IO Board: no PCF8574A expander, no GPIO header lines
GATEWAY_IO_GPIO_CONFIG:board-cm4io = ""

# GATEWAY_BOARD changes the configuration
PACKAGE_ARCH = "${MACHINE_ARCH}"

RDEPENDS:${PN} = " \
    python3-core \
    python3-datetime \
    python3-json \
    python3-logging \
    python3-paho-mqtt \
    python3-gpiod \
"

SYSTEMD_SERVICE:${PN} = "gateway-io.service"
SYSTEMD_AUTO_ENABLE:${PN} = "enable"

do_install() {
    install -d ${D}${libexecdir}/gateway-os
    install -m 0755 ${WORKDIR}/gateway-io.py ${D}${libexecdir}/gateway-os/gateway-io.py

    install -d ${D}${sysconfdir}/default
    sed -e 's|@GATEWAY_IO_MQTT_HOST@|${GATEWAY_IO_MQTT_HOST}|g' \
        -e 's|@GATEWAY_IO_DEVICE_NAME@|${GATEWAY_IO_DEVICE_NAME}|g' \
        -e 's|@GATEWAY_IO_GPIO_CONFIG@|${GATEWAY_IO_GPIO_CONFIG}|g' \
        ${WORKDIR}/gateway-io.conf > ${D}${sysconfdir}/default/gateway-io
    chmod 0644 ${D}${sysconfdir}/default/gateway-io

    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${WORKDIR}/gateway-io.service ${D}${systemd_system_unitdir}/
}

FILES:${PN} = " \
    ${libexecdir}/gateway-os/gateway-io.py \
    ${sysconfdir}/default/gateway-io \
    ${systemd_system_unitdir}/gateway-io.service \
"

# Common MQTT broker login (/etc/default/gateway-mqtt, mqtt-login)
RDEPENDS:${PN} += "gateway-mqtt"
