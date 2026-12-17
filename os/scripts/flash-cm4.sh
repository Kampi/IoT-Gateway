#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert
#
# Writes GatewayOS to the eMMC of a Raspberry Pi CM4 on the CM4 IO Board and
# programs the bootloader EEPROM configuration (scripts/cm4/boot.conf).
# The gateway has no USB device mode: every CM4 gets its first image here,
# all later updates run over the air with RAUC. A gateway that does not boot
# any more is recovered the same way (remove the CM4, flash it again).
#
# CM4 IO Board: jumper "nRPIBOOT" (J2) fitted, USB slave port (J11) to this
# host, then power on. See layers/meta-iot-gateway-os/docs/flashing-cm4.md.
#
# Usage:
#   flash-cm4.sh [--image <file.wic.bz2>] [--device /dev/sdX] [--no-eeprom] [--eeprom-only] [--yes]
#
#   --image        image to write (default: newest gateway-os-image of the build)
#   --device       block device of the eMMC (default: detected, the CM4 shows
#                  up as a new USB mass storage device)
#   --no-eeprom    keep the bootloader EEPROM as it is
#   --eeprom-only  only write the EEPROM configuration
#   --yes          do not ask before writing the device
#
# Settings (environment variables):
#   USBBOOT_DIR    checkout of github.com/raspberrypi/usbboot with rpiboot built
#                  (default: /usr/local/src/usbboot, setup-flash-station.sh)
#   RPIBOOT        rpiboot binary (default: ${USBBOOT_DIR}/rpiboot, else from PATH)
#   MACHINE        Yocto machine of the build (default: raspberrypi4-64)
#   IMAGE, DEVICE  same as --image / --device
set -euo pipefail

OS_DIR=$(cd "$(dirname "$0")/.." && pwd)
SCRIPT_DIR="${OS_DIR}/scripts"
MACHINE=${MACHINE:-raspberrypi4-64}
USBBOOT_DIR=${USBBOOT_DIR:-/usr/local/src/usbboot}
RPIBOOT=${RPIBOOT:-}
IMAGE=${IMAGE:-}
DEVICE=${DEVICE:-}
WITH_EEPROM=1
WITH_IMAGE=1
ASSUME_YES=0

log() { printf '\n==> %s\n' "$*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

while [ $# -gt 0 ]; do
    case "$1" in
        --image) IMAGE=$2; shift ;;
        --device) DEVICE=$2; shift ;;
        --no-eeprom) WITH_EEPROM=0 ;;
        --eeprom-only) WITH_IMAGE=0 ;;
        --yes) ASSUME_YES=1 ;;
        -h|--help) sed -n '4,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
        *) die "unknown option $1 (see --help)" ;;
    esac
    shift
done

if [ -z "${RPIBOOT}" ]; then
    if [ -x "${USBBOOT_DIR}/rpiboot" ]; then
        RPIBOOT=${USBBOOT_DIR}/rpiboot
    else
        RPIBOOT=$(command -v rpiboot || true)
    fi
fi
[ -n "${RPIBOOT}" ] || die "rpiboot not found (USBBOOT_DIR / RPIBOOT, scripts/raspberry-pi/setup-flash-station.sh)"

SUDO=""
[ "$(id -u)" -eq 0 ] || SUDO=sudo

if [ "${WITH_IMAGE}" -eq 1 ]; then
    if [ -z "${IMAGE}" ]; then
        DEPLOY=${OS_DIR}/build/deploy/images/${MACHINE}
        IMAGE=$(ls -t "${DEPLOY}"/gateway-os-image-*.wic.bz2 2>/dev/null | sed -n 1p || true)
        [ -n "${IMAGE}" ] || die "no image in ${DEPLOY}, run 'bitbake gateway-os-image' or use --image"
    fi
    [ -f "${IMAGE}" ] || die "image ${IMAGE} not found"
    command -v bmaptool >/dev/null || die "bmaptool not found (apt install bmap-tools)"
    BMAP="${IMAGE%.bz2}.bmap"
    [ -f "${BMAP}" ] || BMAP="${IMAGE%.wic.bz2}.wic.bmap"
fi

TMP=$(mktemp -d)
trap 'rm -rf "${TMP}"' EXIT

# USB disks of this host: the eMMC of the CM4 is the one that appears after
# rpiboot (vendor/model depend on the rpiboot firmware, so not checked)
usb_disks() {
    lsblk -dnpo NAME,TRAN 2>/dev/null | awk '$2 == "usb" {print $1}'
}

if [ "${WITH_EEPROM}" -eq 1 ]; then
    log "Bootloader EEPROM: ${SCRIPT_DIR}/cm4/boot.conf"
    [ -d "${USBBOOT_DIR}/recovery" ] && [ -d "${USBBOOT_DIR}/tools" ] || \
        die "${USBBOOT_DIR} has no recovery/ and tools/ (usbboot checkout, USBBOOT_DIR)"
    # -L: recovery/ links to ../firmware/2711/ (usbboot, Debian rpiboot)
    cp -rL "${USBBOOT_DIR}/recovery" "${TMP}/recovery"
    ln -s "${USBBOOT_DIR}/tools" "${TMP}/tools"
    cp "${SCRIPT_DIR}/cm4/boot.conf" "${TMP}/recovery/boot.conf"
    # Reboot after the EEPROM is written: with nRPIBOOT still fitted the CM4
    # comes back in USB boot mode for the image
    sed -i 's/^#recovery_reboot=1/recovery_reboot=1/' "${TMP}/recovery/config.txt"
    (cd "${TMP}/recovery" && ./update-pieeprom.sh)
    echo "Waiting for the CM4 in USB boot mode (nRPIBOOT fitted, IO Board powered)..."
    ${SUDO} "${RPIBOOT}" -d "${TMP}/recovery"
    echo "EEPROM written, the CM4 reboots"
    sleep 5
fi

[ "${WITH_IMAGE}" -eq 1 ] || exit 0

log "eMMC as USB mass storage (rpiboot)"
before=$(usb_disks | sort)
if [ -d "${USBBOOT_DIR}/mass-storage-gadget64" ]; then
    ${SUDO} "${RPIBOOT}" -d "${USBBOOT_DIR}/mass-storage-gadget64"
else
    ${SUDO} "${RPIBOOT}"
fi

if [ -z "${DEVICE}" ]; then
    for _ in $(seq 60); do
        DEVICE=$(comm -13 <(echo "${before}") <(usb_disks | sort) | sed -n 1p)
        [ -n "${DEVICE}" ] && break
        sleep 1
    done
    [ -n "${DEVICE}" ] || die "eMMC of the CM4 did not show up, use --device"
fi
[ -b "${DEVICE}" ] || die "${DEVICE} is not a block device"

size=$(lsblk -dnbo SIZE "${DEVICE}")
log "Target ${DEVICE}: $(lsblk -dno VENDOR,MODEL "${DEVICE}" | xargs) $((size / 1000000000)) GB"
# The image (BOOT + 2 rootfs slots + DATA) must fit; minimum is a CM4 with
# 8 GB eMMC (README). Size from the bmap, else at least 7 GB.
need=7000000000
if [ -f "${BMAP}" ]; then
    need=$(sed -n 's|.*<ImageSize> *\([0-9]*\) *</ImageSize>.*|\1|p' "${BMAP}")
    [ -n "${need}" ] || need=7000000000
fi
[ "${size}" -ge "${need}" ] || die "${DEVICE} ($((size / 1000000)) MB) is smaller than the image ($((need / 1000000)) MB), a CM4 with at least 8 GB eMMC is needed"
if [ "${ASSUME_YES}" -ne 1 ]; then
    read -r -p "Write $(basename "${IMAGE}") to ${DEVICE}? All data on it is lost [y/N] " answer
    [ "${answer}" = "y" ] || exit 1
fi

for part in $(lsblk -lnpo NAME "${DEVICE}" | tail -n +2); do
    ${SUDO} umount "${part}" 2>/dev/null || true
done

log "Writing ${IMAGE}"
if [ -f "${BMAP}" ]; then
    ${SUDO} bmaptool copy --bmap "${BMAP}" "${IMAGE}" "${DEVICE}"
else
    ${SUDO} bmaptool copy --nobmap "${IMAGE}" "${DEVICE}"
fi
sync

log "Done: remove the nRPIBOOT jumper, fit the CM4 into the gateway. The first boot grows the DATA partition."
