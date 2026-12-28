# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI:append = " \
    file://ssh.conf \
"

# Root login key (public part), from GATEWAY_KEYS_DIR (os/keys/README.md)
# @USER_CONFIG: Public SSH key(s) allowed to log in as root (authorized_keys format). Empty = no key in the image, the user adds one on the web page
GATEWAY_SSH_AUTHORIZED_KEYS ?= "${GATEWAY_KEYS_DIR}/gateway_ed25519.pub"
do_install[file-checksums] += "${@'${GATEWAY_SSH_AUTHORIZED_KEYS}:True' if d.getVar('GATEWAY_SSH_AUTHORIZED_KEYS') else ''}"

do_install:append() {
    install -d ${D}${sysconfdir}/ssh/sshd_config.d
    install -m 0600 ${WORKDIR}/ssh.conf ${D}${sysconfdir}/ssh/sshd_config.d/

    install -d -m 0700 ${D}${ROOT_HOME}/.ssh
    if [ -n "${GATEWAY_SSH_AUTHORIZED_KEYS}" ]; then
        [ -f "${GATEWAY_SSH_AUTHORIZED_KEYS}" ] || bbfatal "SSH key ${GATEWAY_SSH_AUTHORIZED_KEYS} not found (GATEWAY_KEYS_DIR)"
        install -m 0600 ${GATEWAY_SSH_AUTHORIZED_KEYS} ${D}${ROOT_HOME}/.ssh/authorized_keys
    fi
}

FILES:${PN}-sshd += " \
    ${sysconfdir}/ssh/sshd_config.d/ssh.conf \
    ${ROOT_HOME}/.ssh \
"
