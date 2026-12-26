# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "ESP-NOW bridge: espnow2mqtt, ESP32-C3 firmware and flash-espnow"
DESCRIPTION = "espnow2mqtt publishes every ESP-NOW frame the ESP32-C3 \
(port 4 of the USB hub) receives to MQTT and sends frames from MQTT. \
Contains the firmware of the ESP32-C3 (prebuilt from firmware/ESP32-C3 with \
'make espnow-firmware' in os/) and flash-espnow (esptool). The reset line is \
released at boot by module-reset@esp.service (gateway-module-reset)."
HOMEPAGE = "https://github.com/Kampi/IoT-Gateway/issues/42"
# The firmware image contains ESP-IDF (Apache-2.0, binary Wi-Fi libraries)
LICENSE = "MIT & Apache-2.0"
LIC_FILES_CHKSUM = " \
    file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302 \
    file://${COMMON_LICENSE_DIR}/Apache-2.0;md5=89aea4e17d99a7cacdbeed46a0096b10 \
"

SRC_URI = " \
    file://espnow2mqtt.py \
    file://espnow2mqtt.conf \
    file://espnow2mqtt.service \
    file://espnow-bridge.bin \
    file://flash-espnow \
    file://99-espnow.rules \
"

S = "${WORKDIR}"

inherit systemd

# @USER_CONFIG: USB port (sysfs name) of the ESP32-C3 for /dev/espnow (empty = any port, CM4 IO Board)
ESPNOW_USB_PATH ?= "${GATEWAY_USB_HUB}.4"
ESPNOW_USB_PATH:board-cm4io = ""
# @USER_CONFIG: Wi-Fi channel of ESP-NOW (1..13), all peers must use the same channel
ESPNOW_CHANNEL ?= "1"
# @USER_CONFIG: MAC addresses that always stay in the ESP-NOW peer list (space separated)
ESPNOW_PEERS ?= ""
# @USER_CONFIG: MQTT base topic of espnow2mqtt, @GATEWAY_ID@ = gateway ID (unique per gateway)
ESPNOW_BASE_TOPIC ?= "espnow"
# @USER_CONFIG: MQTT broker host for espnow2mqtt (empty = same as gateway-telemetry, TELEMETRY_MQTT_HOST)
ESPNOW_MQTT_HOST ?= ""
# @USER_CONFIG: Home Assistant MQTT discovery of the bridge and of every sender (RSSI, last seen, numbers of a JSON payload), 1/0
ESPNOW_HA_DISCOVERY ?= "1"
# @USER_CONFIG: Name of the ESP-NOW bridge device in Home Assistant, parent of all ESP-NOW senders
ESPNOW_DEVICE_NAME ?= "IoT-Gateway (ESP-NOW)"

ESPNOW_FW = "${datadir}/espnow/espnow-bridge.bin"

RDEPENDS:${PN} = " \
    gateway-id \
    python3-core \
    python3-json \
    python3-logging \
    python3-paho-mqtt \
    python3-pyserial \
    python3-esptool \
"

# No [Install] section: udev starts the service with /dev/espnow
SYSTEMD_SERVICE:${PN} = "espnow2mqtt.service"
SYSTEMD_AUTO_ENABLE:${PN} = "disable"

do_install() {
    install -d ${D}${libexecdir}/gateway-os
    install -m 0755 ${WORKDIR}/espnow2mqtt.py ${D}${libexecdir}/gateway-os/

    install -d ${D}${sysconfdir}/default
    sed -e 's|@ESPNOW_CHANNEL@|${ESPNOW_CHANNEL}|g' \
        -e 's|@ESPNOW_PEERS@|${ESPNOW_PEERS}|g' \
        -e 's|@ESPNOW_BASE_TOPIC@|${ESPNOW_BASE_TOPIC}|g' \
        -e 's|@ESPNOW_MQTT_HOST@|${ESPNOW_MQTT_HOST}|g' \
        -e 's|@ESPNOW_HA_DISCOVERY@|${ESPNOW_HA_DISCOVERY}|g' \
        -e 's|@ESPNOW_DEVICE_NAME@|${ESPNOW_DEVICE_NAME}|g' \
        ${WORKDIR}/espnow2mqtt.conf > ${D}${sysconfdir}/default/espnow2mqtt
    chmod 0644 ${D}${sysconfdir}/default/espnow2mqtt

    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${WORKDIR}/espnow2mqtt.service ${D}${systemd_system_unitdir}/

    install -d ${D}${datadir}/espnow ${D}${bindir}
    install -m 0644 ${WORKDIR}/espnow-bridge.bin ${D}${ESPNOW_FW}
    sed -e 's|@ESPNOW_FW@|${ESPNOW_FW}|g' ${WORKDIR}/flash-espnow > ${D}${bindir}/flash-espnow
    chmod 0755 ${D}${bindir}/flash-espnow

    install -d ${D}${nonarch_base_libdir}/udev/rules.d
    sed -e 's|@ESPNOW_USB_PATH@|${ESPNOW_USB_PATH}|g' -e 's|KERNELS=="", ||' \
        ${WORKDIR}/99-espnow.rules > ${D}${nonarch_base_libdir}/udev/rules.d/99-espnow.rules
    chmod 0644 ${D}${nonarch_base_libdir}/udev/rules.d/99-espnow.rules
}

FILES:${PN} += "${datadir}/espnow ${nonarch_base_libdir}/udev/rules.d"

# GATEWAY_BOARD changes the udev rule
PACKAGE_ARCH = "${MACHINE_ARCH}"

# Common MQTT broker login (/etc/default/gateway-mqtt, mqtt-login)
RDEPENDS:${PN} += "gateway-mqtt"
