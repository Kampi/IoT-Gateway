# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "LoRa Packet Forwarder for SX1302/SX1303 concentrators (USB and SPI)"
HOMEPAGE = "https://github.com/Lora-net/sx1302_hal"
LICENSE = "BSD-2-Clause"
LIC_FILES_CHKSUM = "file://LICENSE.TXT;md5=d2119120bd616e725f4580070bd9ee19"

SRCREV = "4b42025d1751e04632c0b04160e0d29dbbb222a5"

FILESEXTRAPATHS:prepend := "${THISDIR}/files:${THISDIR}:"

SRC_URI = " \
    git://github.com/Lora-net/sx1302_hal.git;protocol=https;branch=master \
    file://global_conf.json.RAK-USB-EU868 \
    file://99-lora.rules \
    file://set-gateway-id.sh \
    file://services/lora-packet-forwarder.service \
    file://services/lora-gateway-id.service \
"

S = "${WORKDIR}/git"

inherit systemd

LORA_INSTALL_DIR = "/opt/lora-packet-forwarder"

# @USER_CONFIG: Address of the ChirpStack Gateway Bridge (Semtech UDP server)
LORA_SERVER_ADDRESS ?= "localhost"

# @USER_CONFIG: USB port (sysfs name) of the RAK5146 for /dev/lora (empty = any port, CM4 IO Board)
LORA_USB_PATH ?= "${GATEWAY_USB_HUB}.3"
LORA_USB_PATH:board-cm4io = ""
# GATEWAY_BOARD changes the udev rule
PACKAGE_ARCH = "${MACHINE_ARCH}"

SYSTEMD_SERVICE:${PN} = "lora-packet-forwarder.service lora-gateway-id.service"
SYSTEMD_AUTO_ENABLE:${PN} = "enable"

do_configure:append() {
    sed -i 's|$(CC) -L$(LGW_PATH) -L$(LIB_PATH) $< $(OBJDIR)/jitqueue.o -o $@ $(LIBS)|$(CC) -L$(LGW_PATH) -L$(LIB_PATH) $(LDFLAGS) $< $(OBJDIR)/jitqueue.o -o $@ $(LIBS)|' \
        ${S}/packet_forwarder/Makefile
}

do_compile() {
    oe_runmake -C ${S} \
        CC="${CC}" \
        AR="${AR}" \
        ARCH="" \
        CROSS_COMPILE="" \
        CFLAGS="${CFLAGS} -I${S}/libloragw/inc -I${S}/libtools/inc -I${S}/packet_forwarder/inc" \
        LDFLAGS="${LDFLAGS}" \
        libtools libloragw packet_forwarder
}

do_install() {
    install -d ${D}${LORA_INSTALL_DIR}
    install -m 0755 ${S}/packet_forwarder/lora_pkt_fwd ${D}${LORA_INSTALL_DIR}/

    install -d ${D}${LORA_INSTALL_DIR}/config
    install -m 0644 ${WORKDIR}/global_conf.json.RAK-USB-EU868 ${D}${LORA_INSTALL_DIR}/config/global_conf.json
    sed -i 's|@LORA_SERVER_ADDRESS@|${LORA_SERVER_ADDRESS}|g' ${D}${LORA_INSTALL_DIR}/config/global_conf.json

    install -d ${D}${sysconfdir}/udev/rules.d
    sed -e 's|@LORA_USB_PATH@|${LORA_USB_PATH}|g' -e 's|KERNELS=="", ||' \
        ${WORKDIR}/99-lora.rules > ${D}${sysconfdir}/udev/rules.d/99-lora.rules
    chmod 0644 ${D}${sysconfdir}/udev/rules.d/99-lora.rules

    install -m 0755 ${WORKDIR}/set-gateway-id.sh ${D}${LORA_INSTALL_DIR}/

    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${WORKDIR}/services/lora-packet-forwarder.service ${D}${systemd_system_unitdir}/
    install -m 0644 ${WORKDIR}/services/lora-gateway-id.service ${D}${systemd_system_unitdir}/
}

FILES:${PN} = " \
    ${LORA_INSTALL_DIR} \
    ${sysconfdir}/udev/rules.d/99-lora.rules \
    ${systemd_system_unitdir}/lora-packet-forwarder.service \
    ${systemd_system_unitdir}/lora-gateway-id.service \
"
