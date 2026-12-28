#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert
#
# Builds the GatewayOS image that is published: in its own folder
# (build-release) with a fixed configuration, without the local.conf and the
# secrets of the normal build. The build stops if the image contains a login,
# a key or an own address (classes/gateway-release.bbclass).
#
# Usage:
#   build-release.sh [--keys <folder>] [--allow-dirty]
#
#   --keys         RAUC keys of create-release-keys.sh (default: ~/gateway-release-keys)
#   --allow-dirty  build with uncommitted changes, only for tests
#
# Result: export/gateway-os-<version>/ with the files of the GitHub release
set -euo pipefail

OS_DIR=$(cd "$(dirname "$0")/.." && pwd)
LAYER=${OS_DIR}/layers/meta-iot-gateway-os
BUILD=${OS_DIR}/build-release
KEYS=${GATEWAY_RELEASE_KEYS_DIR:-${HOME}/gateway-release-keys}
MACHINE=raspberrypi4-64
DIRTY=0
# Limit of GitHub per file of a release
MAX_SIZE=$((2 * 1024 * 1024 * 1024))

log() { printf '\n==> %s\n' "$*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

while [ $# -gt 0 ]; do
    case "$1" in
        --keys) [ $# -ge 2 ] || die "--keys needs a folder"; KEYS=$2; shift ;;
        --allow-dirty) DIRTY=1 ;;
        -h|--help) sed -n '4,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
        *) die "unknown option $1 (see --help)" ;;
    esac
    shift
done

log "Checks"
[ -d "${KEYS}" ] || die "no release keys in ${KEYS}, create them with scripts/create-release-keys.sh"
KEYS=$(cd "${KEYS}" && pwd)
for file in ca.cert.pem release-1.key.pem release-1.cert.pem; do
    [ -f "${KEYS}/${file}" ] || die "${KEYS}/${file} is missing"
done
openssl verify -CAfile "${KEYS}/ca.cert.pem" "${KEYS}/release-1.cert.pem" >/dev/null || \
    die "release-1.cert.pem was not issued by ca.cert.pem"
[ "$(openssl x509 -in "${KEYS}/release-1.cert.pem" -noout -pubkey)" = "$(openssl pkey -in "${KEYS}/release-1.key.pem" -pubout)" ] || \
    die "release-1.key.pem does not belong to release-1.cert.pem"
fingerprint() { openssl x509 -in "$1" -noout -fingerprint -sha256; }
[ "$(fingerprint "${KEYS}/ca.cert.pem")" != "$(fingerprint "${OS_DIR}/keys/rauc/ca.cert.pem")" ] || \
    die "${KEYS} contains the public debug keys"
[ ! -f "${KEYS}/ca.key.pem" ] || echo "WARNING: ${KEYS}/ca.key.pem is on this PC, keep it offline"
if [ -n "$(git -C "${OS_DIR}" status --porcelain -- "${OS_DIR}" "${OS_DIR}/../firmware")" ]; then
    [ "${DIRTY}" -eq 1 ] || die "uncommitted changes in os/ or firmware/, the image would not match a commit (--allow-dirty for a test)"
    echo "WARNING: uncommitted changes, do not publish this build"
fi
VERSION=$(sed -n 's/^DISTRO_VERSION = "\(.*\)"/\1/p' "${LAYER}/conf/distro/gateway-os.conf")
[ -n "${VERSION}" ] || die "DISTRO_VERSION not found"
echo "GatewayOS ${VERSION}, commit $(git -C "${OS_DIR}" rev-parse --short HEAD), keys ${KEYS}"

mkdir -p "${BUILD}/conf"
# Always from an empty folder, the stamps in tmp must match deploy. Finished
# tasks come from the sstate cache
rm -rf "${BUILD}/tmp" "${BUILD}/deploy" "${BUILD}/conf/site.conf" "${BUILD}/conf/auto.conf"
{
    cat "${LAYER}/conf/templates/gateway-os-release/local.conf.sample"
    printf '\nGATEWAY_RELEASE_KEYS_DIR = "%s"\n' "${KEYS}"
} > "${BUILD}/conf/local.conf"
cp "${LAYER}/conf/templates/gateway-os/bblayers.conf.sample" "${BUILD}/conf/bblayers.conf"

log "Build"
# The environment script uses unset variables
set +u
# shellcheck disable=SC1091
source "${OS_DIR}/layers/openembedded-core/oe-init-build-env" "${BUILD}" >/dev/null
set -u
bitbake gateway-os-image gateway-os-bundle

log "Files of the release"
IMAGES=${BUILD}/deploy/images/${MACHINE}
NAME=gateway-os-${VERSION}-mainboard
OUT=${OS_DIR}/export/gateway-os-${VERSION}
rm -rf "${OUT}"
mkdir -p "${OUT}"
cp -L "${IMAGES}/gateway-os-image-${MACHINE}.rootfs.wic.bz2" "${OUT}/${NAME}.wic.bz2"
cp -L "${IMAGES}/gateway-os-image-${MACHINE}.rootfs.wic.bmap" "${OUT}/${NAME}.wic.bmap"
cp -L "${IMAGES}/gateway-os-bundle-${MACHINE}.raucb" "${OUT}/${NAME}.raucb"
# The bundle must be signed by the release key (CMS signature at its end)
python3 - "${OUT}/${NAME}.raucb" > "${OUT}/.signature" <<'PY'
import os
import sys

with open(sys.argv[1], "rb") as f:
    f.seek(-8, os.SEEK_END)
    size = int.from_bytes(f.read(8), "big")
    f.seek(-8 - size, os.SEEK_END)
    sys.stdout.buffer.write(f.read(size))
PY
openssl cms -verify -inform DER -in "${OUT}/.signature" -CAfile "${KEYS}/ca.cert.pem" -out /dev/null 2>/dev/null || \
    die "the bundle is not signed by the release key"
rm "${OUT}/.signature"

LICENSES=$(find "${BUILD}/deploy/licenses" -path "*gateway-os-image*" -name license.manifest | head -1)
[ -n "${LICENSES}" ] || die "license manifest not found"
cp "${LICENSES}" "${OUT}/${NAME}-licenses.txt"
[ -d "${BUILD}/deploy/sources" ] || die "sources of the copyleft packages not found (archiver)"
tar -C "${BUILD}/deploy" -cf "${OUT}/gateway-os-${VERSION}-sources.tar" sources
# Too large for one file of a GitHub release: split it
if [ "$(stat -c %s "${OUT}/gateway-os-${VERSION}-sources.tar")" -ge "${MAX_SIZE}" ]; then
    split -b 1900M -d "${OUT}/gateway-os-${VERSION}-sources.tar" "${OUT}/gateway-os-${VERSION}-sources.tar.part"
    rm "${OUT}/gateway-os-${VERSION}-sources.tar"
fi
for file in "${OUT}"/*; do
    [ "$(stat -c %s "${file}")" -lt "${MAX_SIZE}" ] || die "$(basename "${file}") is larger than 2 GiB"
done
(cd "${OUT}" && sha256sum -- * > SHA256SUMS)
ls -lh "${OUT}"
[ "${DIRTY}" -eq 0 ] || echo "Test build (--allow-dirty): do not publish it"
