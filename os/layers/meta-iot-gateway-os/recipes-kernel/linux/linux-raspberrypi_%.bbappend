# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

FILESEXTRAPATHS:prepend := "${THISDIR}/${PN}:"

# Devicetree of the IoT-Gateway rev 2.0.0 (CM4) and kernel config fragments
SRC_URI:append = " \
    file://iot-gateway-cm4.dts \
    file://wireless.cfg \
    file://peripherals.cfg \
    file://multimedia.cfg \
    file://networking.cfg \
    file://rauc.cfg \
    file://system.cfg \
    file://no-can.cfg \
    file://usb-classes.cfg \
"

# KERNEL_DEVICETREE (gateway-os.conf) lists broadcom/iot-gateway-cm4.dtb, the
# source is copied next to bcm2711-rpi-cm4.dts before the kernel is built.
do_configure:append() {
    install -m 0644 ${WORKDIR}/iot-gateway-cm4.dts ${S}/arch/arm64/boot/dts/broadcom/
    if ! grep -q 'iot-gateway-cm4.dtb' ${S}/arch/arm64/boot/dts/broadcom/Makefile; then
        echo 'dtb-$(CONFIG_ARCH_BCM2835) += iot-gateway-cm4.dtb' >> ${S}/arch/arm64/boot/dts/broadcom/Makefile
    fi
}
