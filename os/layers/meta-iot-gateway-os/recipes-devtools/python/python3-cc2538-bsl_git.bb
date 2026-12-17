# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "Flash tool for the ROM serial bootloader of TI CC13xx/CC26xx/CC2538"
DESCRIPTION = "cc2538-bsl talks to the ROM bootloader (BSL) of TI CC13xx, \
CC26xx and CC2538 over UART: erase, write, verify, read. Used by \
flash-cc2652p to update the Z-Stack firmware of the Zigbee coordinator."
HOMEPAGE = "https://github.com/JelmerT/cc2538-bsl"
LICENSE = "BSD-3-Clause"
LIC_FILES_CHKSUM = "file://LICENSE.md;md5=a2cee771ddd0dc940db76cc9c2717eb1"

# The tags of the project are old (2.1 = 2016), releases are commits on main
SRC_URI = "git://github.com/JelmerT/cc2538-bsl.git;protocol=https;branch=main"
SRCREV = "70cb9f702c3c97c2978e0706556fc15c05ca2c9a"
PV = "2.1+git"

S = "${WORKDIR}/git"

inherit python_setuptools_build_meta

# Version from setuptools-scm, fixed instead of derived from git tags
DEPENDS += "python3-setuptools-scm-native"
export SETUPTOOLS_SCM_PRETEND_VERSION = "2.1.post1"

# intelhex: .hex firmware files (python-magic is optional, without it the
# file type is taken from the extension)
RDEPENDS:${PN} += "python3-pyserial python3-intelhex python3-core"
