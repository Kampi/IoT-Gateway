# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "nftables firewall of the IoT Gateway"
DESCRIPTION = "Drops all incoming traffic except SSH, mDNS, the OpenThread \
border router (REST API, Border Agent, TREL) and the DHCP/DHCPv6 client; on \
the captive portal access point uap0 only DHCP, DNS and HTTP. Forwards only \
between the Thread network (wpan0) and the LAN. Rules in \
/etc/nftables/gateway-firewall.nft, loaded before the network comes up."
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = " \
    file://gateway-firewall.nft \
    file://gateway-firewall.service \
"

S = "${WORKDIR}"

inherit systemd

# @USER_CONFIG: Additional TCP ports open on all interfaces but uap0, space separated (e.g. 8080 for the Zigbee2MQTT frontend)
GATEWAY_FIREWALL_TCP_PORTS ?= ""
# @USER_CONFIG: Additional UDP ports open on all interfaces but uap0, space separated
GATEWAY_FIREWALL_UDP_PORTS ?= ""

# OTBR_BORDER_AGENT_PORT and OTBR_TREL_PORT come from gateway-os.conf
# (shared with ot-br-posix_%.bbappend, which fixes the ports there)

RDEPENDS:${PN} = "nftables"

SYSTEMD_SERVICE:${PN} = "gateway-firewall.service"
SYSTEMD_AUTO_ENABLE:${PN} = "enable"

def nft_elements(d, var):
    ports = d.getVar(var).split()
    for port in ports:
        if not port.isdigit() or not 0 < int(port) < 65536:
            bb.fatal("%s: '%s' is not a port number" % (var, port))
    return "elements = { %s }" % ", ".join(ports) if ports else ""

do_install() {
    install -d ${D}${sysconfdir}/nftables
    sed -e 's|@EXTRA_TCP_ELEMENTS@|${@nft_elements(d, "GATEWAY_FIREWALL_TCP_PORTS")}|' \
        -e 's|@EXTRA_UDP_ELEMENTS@|${@nft_elements(d, "GATEWAY_FIREWALL_UDP_PORTS")}|' \
        -e 's|@OTBR_BORDER_AGENT_PORT@|${OTBR_BORDER_AGENT_PORT}|' \
        -e 's|@OTBR_TREL_PORT@|${OTBR_TREL_PORT}|' \
        ${WORKDIR}/gateway-firewall.nft > ${D}${sysconfdir}/nftables/gateway-firewall.nft
    chmod 0644 ${D}${sysconfdir}/nftables/gateway-firewall.nft

    install -d ${D}${systemd_system_unitdir}
    install -m 0644 ${WORKDIR}/gateway-firewall.service ${D}${systemd_system_unitdir}/
}

FILES:${PN} = " \
    ${sysconfdir}/nftables/gateway-firewall.nft \
    ${systemd_system_unitdir}/gateway-firewall.service \
"
