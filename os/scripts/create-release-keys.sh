#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert
#
# Creates the RAUC keys of the published GatewayOS image: a CA (its
# certificate is the keyring on every gateway) and a release key that signs
# the bundles. Run it once and by yourself: it asks for the passphrase of the CA.
#
# Usage:
#   create-release-keys.sh [<folder>]     (default: ~/gateway-release-keys)
#
# Afterwards move ca.key.pem to an offline medium and keep a second copy of
# everything. Without the CA key AND the release key no gateway in the field
# can be updated any more, it has to be flashed again.
set -euo pipefail
umask 077

OS_DIR=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-${HOME}/gateway-release-keys}
DAYS_CA=7300
DAYS_RELEASE=3650

die() { echo "ERROR: $*" >&2; exit 1; }

OUT=$(realpath -m "${OUT}")
case "${OUT}/" in
    "$(cd "${OS_DIR}/.." && pwd)"/*) die "${OUT} is inside of the repository, use another folder" ;;
esac
mkdir -p "${OUT}"
[ -z "$(ls -A "${OUT}")" ] || die "${OUT} is not empty, existing keys are never replaced"

CNF=${OS_DIR}/keys/rauc/openssl.cnf
TMP=$(mktemp -d)
trap 'rm -rf "${TMP}"' EXIT
sed 's/^CN = .*/CN = IoT-Gateway RAUC Release CA/' "${CNF}" > "${TMP}/ca.cnf"

echo "==> CA (choose a long passphrase, it is needed for every new release key)"
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:4096 -aes256 -out "${OUT}/ca.key.pem"
openssl req -x509 -new -key "${OUT}/ca.key.pem" -out "${OUT}/ca.cert.pem" -sha256 -days "${DAYS_CA}" \
    -config "${TMP}/ca.cnf" -extensions v3_ca

echo "==> Release key, signed by the CA"
openssl req -newkey rsa:4096 -nodes -keyout "${OUT}/release-1.key.pem" -out "${TMP}/release-1.csr" \
    -subj "/O=IoT-Gateway/CN=IoT-Gateway RAUC Release-1" 2>/dev/null
openssl x509 -req -in "${TMP}/release-1.csr" -CA "${OUT}/ca.cert.pem" -CAkey "${OUT}/ca.key.pem" \
    -set_serial "0x$(openssl rand -hex 16)" -out "${OUT}/release-1.cert.pem" -sha256 -days "${DAYS_RELEASE}" \
    -extfile "${CNF}" -extensions v3_leaf
openssl verify -CAfile "${OUT}/ca.cert.pem" "${OUT}/release-1.cert.pem"

cat <<MSG

Keys in ${OUT}:
  ca.key.pem           CA, with passphrase: move it to an offline medium
  ca.cert.pem          keyring of the image, public
  release-1.key.pem    signs the bundles, stays on the build PC, secret
  release-1.cert.pem   its certificate, public
Make a backup of all four files.
MSG
