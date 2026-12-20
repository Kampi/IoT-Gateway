# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "Automount of USB sticks on /run/media/<device>"
DESCRIPTION = "udev rule that mounts file systems on USB storage devices \
(USB-A port X1701) on access with systemd-mount: FAT, exFAT, NTFS, ext4, \
without setuid, device files and executables."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = "file://99-usb-storage.rules"

S = "${WORKDIR}"

inherit allarch

# systemd-mount
RDEPENDS:${PN} = "systemd-extra-utils"

do_install() {
    install -d ${D}${nonarch_base_libdir}/udev/rules.d
    install -m 0644 ${WORKDIR}/99-usb-storage.rules ${D}${nonarch_base_libdir}/udev/rules.d/
}

FILES:${PN} = "${nonarch_base_libdir}/udev/rules.d"
