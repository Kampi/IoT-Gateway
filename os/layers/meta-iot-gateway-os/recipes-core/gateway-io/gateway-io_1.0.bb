# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "GPIO header and CAN bus to MQTT / Home Assistant"
DESCRIPTION = "Makes the lines of the GPIO header (gpio-num0..7) switches or \
binary sensors in Home Assistant (MQTT discovery) and bridges SocketCAN \
interfaces to MQTT: raw frames per CAN ID and, with a DBC file, decoded \
signals as Home Assistant sensors. Sending from MQTT is optional. Settings \
in /etc/default/gateway-io."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = " \
    file://gateway-io.py \
    file://gateway-io.conf \
    file://gateway-io.service \
"

S = "${WORKDIR}"

inherit systemd

# @USER_CONFIG: MQTT broker host for the GPIO/CAN bridge (empty = same as gateway-telemetry, TELEMETRY_MQTT_HOST)
GATEWAY_IO_MQTT_HOST ?= ""
# @USER_CONFIG: Name of the I/O device in Home Assistant (GPIO header, CAN)
GATEWAY_IO_DEVICE_NAME ?= "IoT-Gateway (I/O)"
# @USER_CONFIG: GPIO header lines as Home Assistant entities, "<line>=switch|binary_sensor|off[,inverted][,on]" space separated (empty = none)
GATEWAY_IO_GPIO_CONFIG ?= "gpio-num0=binary_sensor gpio-num1=binary_sensor gpio-num2=binary_sensor gpio-num3=binary_sensor gpio-num4=binary_sensor gpio-num5=binary_sensor gpio-num6=binary_sensor gpio-num7=binary_sensor"
# Dahlia: the gpio-num SODIMM pins are not on a header there
GATEWAY_IO_GPIO_CONFIG:board-dahlia = ""
# Empty: CAN is disabled (no transceiver on the mainboard, gateway-can not in the image)
# @USER_CONFIG: CAN interfaces bridged to MQTT (space separated, empty = no CAN bridge)
GATEWAY_IO_CAN_INTERFACES ?= ""
# @USER_CONFIG: Raw CAN frames to MQTT: off, changes (only when the data changed) or all
GATEWAY_IO_CAN_RAW_MODE ?= "changes"
# @USER_CONFIG: DBC file on the build host, installed as /etc/gateway-io/can.dbc (empty = none, can be copied there on the gateway)
GATEWAY_IO_DBC_FILE ?= ""
# @USER_CONFIG: Allow sending CAN frames from MQTT (1/0); anybody who can publish on the broker can then write to the bus
GATEWAY_IO_CAN_TX_ENABLE ?= "0"

# GATEWAY_BOARD changes the configuration
PACKAGE_ARCH = "${MACHINE_ARCH}"

RDEPENDS:${PN} = " \
    python3-core \
    python3-json \
    python3-logging \
    python3-paho-mqtt \
    python3-gpiod \
    python3-can \
    python3-cantools \
    iproute2 \
"

SYSTEMD_SERVICE:${PN} = "gateway-io.service"
SYSTEMD_AUTO_ENABLE:${PN} = "enable"

do_install[file-checksums] += "${@'${GATEWAY_IO_DBC_FILE}:True' if d.getVar('GATEWAY_IO_DBC_FILE') else ''}"

do_install() {
    install -d ${D}${libexecdir}/gateway-os
    install -m 0755 ${WORKDIR}/gateway-io.py ${D}${libexecdir}/gateway-os/gateway-io.py

    install -d ${D}${sysconfdir}/default
    sed -e 's|@GATEWAY_IO_MQTT_HOST@|${GATEWAY_IO_MQTT_HOST}|g' \
        -e 's|@GATEWAY_IO_DEVICE_NAME@|${GATEWAY_IO_DEVICE_NAME}|g' \
        -e 's|@GATEWAY_IO_GPIO_CONFIG@|${GATEWAY_IO_GPIO_CONFIG}|g' \
        -e 's|@GATEWAY_IO_CAN_INTERFACES@|${GATEWAY_IO_CAN_INTERFACES}|g' \
        -e 's|@GATEWAY_IO_CAN_RAW_MODE@|${GATEWAY_IO_CAN_RAW_MODE}|g' \
        -e 's|@GATEWAY_IO_CAN_TX_ENABLE@|${GATEWAY_IO_CAN_TX_ENABLE}|g' \
        ${WORKDIR}/gateway-io.conf > ${D}${sysconfdir}/default/gateway-io
    chmod 0644 ${D}${sysconfdir}/default/gateway-io

    # DBC file: from the build or copied to /etc/gateway-io on the gateway
    install -d ${D}${sysconfdir}/gateway-io
    if [ -n "${GATEWAY_IO_DBC_FILE}" ]; then
        [ -f "${GATEWAY_IO_DBC_FILE}" ] || bbfatal "GATEWAY_IO_DBC_FILE ${GATEWAY_IO_DBC_FILE} not found"
        install -m 0644 "${GATEWAY_IO_DBC_FILE}" ${D}${sysconfdir}/gateway-io/can.dbc
    fi

    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${WORKDIR}/gateway-io.service ${D}${systemd_system_unitdir}/
}

FILES:${PN} = " \
    ${libexecdir}/gateway-os/gateway-io.py \
    ${sysconfdir}/default/gateway-io \
    ${sysconfdir}/gateway-io \
    ${systemd_system_unitdir}/gateway-io.service \
"
