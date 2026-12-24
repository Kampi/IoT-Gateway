# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

# brcmfmac looks for brcm/brcmfmac43455-sdio.<first devicetree compatible>.bin
# (then brcmfmac43455-sdio.bin). iot-gateway-cm4.dts starts with
# "kampis-elektroecke,iot-gateway-cm4", for which the package has no files:
# without these links the CYW43455 gets no firmware and there is no wlan0.
# Same files as for "raspberrypi,4-compute-module".
GATEWAY_DT_COMPATIBLE ?= "kampis-elektroecke,iot-gateway-cm4"

do_install:append() {
    cd ${D}${nonarch_base_libdir}/firmware/brcm
    for ext in bin clm_blob txt; do
        ln -sf "$(readlink brcmfmac43455-sdio.raspberrypi,4-compute-module.${ext})" \
            "brcmfmac43455-sdio.${GATEWAY_DT_COMPATIBLE}.${ext}"
    done
}
