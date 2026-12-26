# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "Common MQTT broker login of all GatewayOS services"
DESCRIPTION = "Installs /etc/default/gateway-mqtt (GATEWAY_MQTT_USERNAME, \
GATEWAY_MQTT_PASSWORD, only readable by root), read by every service that talks to \
the broker, and the helper mqtt-login that hands the login to services \
without an own way to read it (Zigbee2MQTT, ChirpStack Gateway Bridge, \
Theengs Gateway, mosquitto_pub). The login comes from the file \
GATEWAY_MQTT_LOGIN_FILE (default os/secrets/mqtt.conf, ignored by git); \
without it the services connect anonymously."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = " \
    file://gateway-mqtt.conf \
    file://mqtt-login \
"

S = "${WORKDIR}"

# @USER_CONFIG: MQTT broker login of all services (GATEWAY_MQTT_USERNAME / GATEWAY_MQTT_PASSWORD, see os/secrets/mqtt.conf.sample). Missing file = anonymous connection
GATEWAY_MQTT_LOGIN_FILE ?= "${GATEWAY_SECRETS_DIR}/mqtt.conf"

# Rebuild when the login file appears, changes or disappears
do_install[file-checksums] += "${GATEWAY_MQTT_LOGIN_FILE}:${@os.path.exists(d.getVar('GATEWAY_MQTT_LOGIN_FILE'))}"

RDEPENDS:${PN} = "python3-core python3-json"

do_install() {
    install -d ${D}${sysconfdir}/default
    login="${GATEWAY_MQTT_LOGIN_FILE}"
    if [ -f "${login}" ]; then
        # Only GATEWAY_MQTT_USERNAME / GATEWAY_MQTT_PASSWORD in double quotes, without the
        # characters systemd (EnvironmentFile=) and sh treat differently
        bad=$(grep -nvE '^[[:space:]]*(#.*)?$|^(GATEWAY_MQTT_USERNAME|GATEWAY_MQTT_PASSWORD)="[^"\\$`]*"[[:space:]]*$' "${login}" || true)
        [ -z "${bad}" ] || bbfatal "${login}: invalid line(s), only GATEWAY_MQTT_USERNAME=\"...\" and GATEWAY_MQTT_PASSWORD=\"...\" without \", \\, \$ and \` (os/secrets/mqtt.conf.sample):
${bad}"
        grep -qE '^GATEWAY_MQTT_USERNAME="[^"]+"' "${login}" || bbwarn "${login}: GATEWAY_MQTT_USERNAME is empty, the services connect anonymously"
        install -m 0600 "${login}" ${D}${sysconfdir}/default/gateway-mqtt
        bbnote "MQTT login from ${login} installed, the image contains it"
    else
        install -m 0600 ${WORKDIR}/gateway-mqtt.conf ${D}${sysconfdir}/default/gateway-mqtt
    fi

    install -d ${D}${libexecdir}/gateway-os
    install -m 0755 ${WORKDIR}/mqtt-login ${D}${libexecdir}/gateway-os/mqtt-login
}

FILES:${PN} = " \
    ${sysconfdir}/default/gateway-mqtt \
    ${libexecdir}/gateway-os/mqtt-login \
"
