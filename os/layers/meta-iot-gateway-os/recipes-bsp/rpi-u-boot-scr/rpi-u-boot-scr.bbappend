# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

# GatewayOS boot script: A/B slot selection for RAUC, kernel and devicetree
# from the selected rootfs slot (files/boot.cmd.in replaces the script of
# meta-raspberrypi). The firmware's devicetree on BOOT only serves the
# firmware itself and U-Boot.
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

do_compile:prepend() {
    sed -i -e 's/@@GATEWAY_DTB@@/${GATEWAY_DTB}/g' "${WORKDIR}/boot.cmd.in"
}
do_compile[vardeps] += "GATEWAY_DTB"
