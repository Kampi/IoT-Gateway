# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "Flash tool for Espressif chips"
DESCRIPTION = "Used by flash-espnow to update the firmware of the ESP32-C3. \
Only esptool: espefuse and espsecure (eFuses, secure boot keys) are left out \
together with their dependencies."
HOMEPAGE = "https://github.com/espressif/esptool"
LICENSE = "GPL-2.0-or-later"
LIC_FILES_CHKSUM = "file://LICENSE;md5=b234ee4d69f5fce4486a80fdaf4a4263"

# 4.x: esptool 5 needs rich-click, which meta-python (scarthgap) does not have
SRC_URI[sha256sum] = "e2e8f4faa4016198f573ce346ee2a8bb817f71f15065d1b7b860f3f4899e3c1e"

inherit pypi setuptools3

do_install:append() {
    rm -rf ${D}${PYTHON_SITEPACKAGES_DIR}/espefuse ${D}${PYTHON_SITEPACKAGES_DIR}/espsecure \
        ${D}${PYTHON_SITEPACKAGES_DIR}/esp_rfc2217_server
    rm -f ${D}${bindir}/espefuse.py ${D}${bindir}/espsecure.py ${D}${bindir}/esp_rfc2217_server.py
}

RDEPENDS:${PN} += " \
    python3-core \
    python3-compression \
    python3-crypt \
    python3-intelhex \
    python3-io \
    python3-json \
    python3-pyserial \
"
