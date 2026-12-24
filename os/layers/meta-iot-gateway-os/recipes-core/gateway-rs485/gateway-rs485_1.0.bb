# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "RS485 port: FT230XQ EEPROM provisioning and /dev/rs485"
DESCRIPTION = "The THVD1400 RS485 transceiver switches its driver with \
CBUS0 of the FT230XQ USB UART (USB hub port 1), which must be configured as \
TXDEN in the EEPROM of the FT230X. rs485-provision reads the EEPROM back \
and only writes it if CBUS0 or the strings differ (limited MTP write \
cycles). Runs when the FT230X appears (udev). The udev rule links the port \
to /dev/rs485."
HOMEPAGE = "https://github.com/Kampi/IoT-Gateway/issues/38"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = " \
    file://rs485-provision \
    file://rs485-provision@.service \
    file://99-rs485.rules \
"

S = "${WORKDIR}"

# @USER_CONFIG: USB product string written to the EEPROM of the FT230X (RS485 port), matched by the udev rule for /dev/rs485
GATEWAY_RS485_PRODUCT ?= "IoT-Gateway RS485"
# @USER_CONFIG: USB manufacturer string written to the EEPROM of the FT230X (RS485 port)
GATEWAY_RS485_MANUFACTURER ?= "Kampis Elektroecke"

# Port of the FT230X on the USB hub USB2514 (port 1) behind the USB 2.0 port
# of the CM4 (dwc2, bus 1): sysfs name <bus>-<hub port>.<port>. Check on the
# hardware with "ls /sys/bus/usb/devices/" if /dev/rs485 does not appear.
# CM4 IO Board: no RS485 port, nothing is provisioned (an FT230X adapter
# plugged in there is never reprogrammed).
# @USER_CONFIG: sysfs name of the USB device of the RS485 FT230X (empty = never program an EEPROM)
GATEWAY_RS485_USB_PATH ?= "${GATEWAY_USB_HUB}.1"
GATEWAY_RS485_USB_PATH:board-cm4io = ""

RDEPENDS:${PN} = "ftdi-eeprom gateway-id"

do_install() {
    install -d ${D}${libexecdir}/gateway-os
    sed -e 's|@GATEWAY_RS485_PRODUCT@|${GATEWAY_RS485_PRODUCT}|g' \
        -e 's|@GATEWAY_RS485_MANUFACTURER@|${GATEWAY_RS485_MANUFACTURER}|g' \
        -e 's|@GATEWAY_RS485_USB_PATH@|${GATEWAY_RS485_USB_PATH}|g' \
        ${WORKDIR}/rs485-provision > ${D}${libexecdir}/gateway-os/rs485-provision
    chmod 0755 ${D}${libexecdir}/gateway-os/rs485-provision

    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${WORKDIR}/rs485-provision@.service ${D}${systemd_system_unitdir}/

    install -d ${D}${nonarch_base_libdir}/udev/rules.d
    sed -e 's|@GATEWAY_RS485_PRODUCT@|${GATEWAY_RS485_PRODUCT}|g' \
        -e 's|@GATEWAY_RS485_USB_PATH@|${GATEWAY_RS485_USB_PATH}|g' \
        ${WORKDIR}/99-rs485.rules > ${D}${nonarch_base_libdir}/udev/rules.d/99-rs485.rules
    if [ -z "${GATEWAY_RS485_USB_PATH}" ]; then
        sed -i -e '/rs485-provision@/d' -e 's|KERNELS=="", ||' ${D}${nonarch_base_libdir}/udev/rules.d/99-rs485.rules
    fi
}

# GATEWAY_BOARD changes the udev rule
PACKAGE_ARCH = "${MACHINE_ARCH}"

FILES:${PN} = " \
    ${libexecdir}/gateway-os/rs485-provision \
    ${systemd_system_unitdir}/rs485-provision@.service \
    ${nonarch_base_libdir}/udev/rules.d/99-rs485.rules \
"
