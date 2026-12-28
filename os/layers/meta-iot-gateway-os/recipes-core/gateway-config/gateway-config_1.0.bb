# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "Application settings of the gateway, changed on the device"
DESCRIPTION = "Web page in the LAN (gateway-web, HTTPS) and command line tool \
(gateway-config) for the MQTT broker of all services, the Home Assistant \
device, updates, backup and the access to the Thread border router. The \
settings are in /etc/default/gateway-mqtt and /etc/gateway-config. The \
captive portal uses the Python modules too."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = " \
    file://gateway_config.py \
    file://gateway_ui.py \
    file://gateway_web.py \
    file://gateway-web.service \
"

S = "${WORKDIR}"

inherit systemd

# File name of the RAUC bundle (update server)
PACKAGE_ARCH = "${MACHINE_ARCH}"

RDEPENDS:${PN} = " \
    gateway-mqtt \
    iproute2 \
    openssl-bin \
    python3-core \
    python3-crypt \
    python3-html \
    python3-io \
    python3-json \
    python3-netclient \
    python3-netserver \
    python3-shell \
    python3-threading \
    python3-unixadmin \
"

SYSTEMD_SERVICE:${PN} = "gateway-web.service"
SYSTEMD_AUTO_ENABLE:${PN} = "enable"

do_install() {
    install -d ${D}${libexecdir}/gateway-os
    sed -e 's|@MACHINE@|${MACHINE}|g' \
        ${WORKDIR}/gateway_config.py > ${D}${libexecdir}/gateway-os/gateway_config.py
    chmod 0755 ${D}${libexecdir}/gateway-os/gateway_config.py
    install -m 0644 ${WORKDIR}/gateway_ui.py ${D}${libexecdir}/gateway-os/gateway_ui.py
    install -m 0755 ${WORKDIR}/gateway_web.py ${D}${libexecdir}/gateway-os/gateway_web.py

    install -d ${D}${bindir}
    ln -s ${libexecdir}/gateway-os/gateway_config.py ${D}${bindir}/gateway-config

    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${WORKDIR}/gateway-web.service ${D}${systemd_system_unitdir}/
}

FILES:${PN} = " \
    ${libexecdir}/gateway-os/gateway_config.py \
    ${libexecdir}/gateway-os/gateway_ui.py \
    ${libexecdir}/gateway-os/gateway_web.py \
    ${bindir}/gateway-config \
    ${systemd_system_unitdir}/gateway-web.service \
"
