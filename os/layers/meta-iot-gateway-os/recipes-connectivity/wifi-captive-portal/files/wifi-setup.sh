#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

# WiFi orchestrator: scans on wlan0 (STA), runs portal on uap0 (AP).
# wlan0 is managed by NetworkManager; uap0 is NM-unmanaged (AP only). The
# CYW43455 of the CM4 (brcmfmac) has no AP interface of its own: uap0 is
# added to wlan0 as virtual interface while the portal runs (one AP + one
# STA on the same channel is supported by the firmware).

set -euo pipefail

STA_IFACE="@GATEWAY_WIFI_IFACE@"
ETH_IFACE="@GATEWAY_ETH_IFACE@"
AP_IFACE="uap0"
AP_IP="192.168.4.1"
SCAN_CACHE="/run/wifi-scan-cache.json"
DNSMASQ_PID="/run/dnsmasq-captive.pid"
PORTAL_PID="/run/captive-portal.pid"
CONNECT_TIMEOUT=45
# Written by gateway-web at the first visit in the LAN
ADMIN_FILE="/etc/gateway-config/admin"
# The STA interface existed in this boot (in /run, so cleared by a reboot)
STA_SEEN="/run/wifi-setup.sta-seen"
# Time (epoch s) since which the STA interface is missing
STA_LOST_SINCE="/run/wifi-setup.sta-lost-since"
# Reboot after the STA interface is missing this long
STA_LOST_REBOOT_S=600

log() { echo "[wifi-setup] $*"; }

# The STA interface vanishes when the WiFi firmware hangs and the driver gives
# up on the chip (seen on rev 1.x, possible with brcmfmac too).
# Only a reboot power-cycles the chip (WL_REG_ON). Reboot only if the
# interface existed earlier in this boot, so a module without WiFi or a chip that
# stays dead after the reboot does not cause a reboot loop.
check_sta_iface() {
    if [ -e "/sys/class/net/$STA_IFACE" ]; then
        touch "$STA_SEEN"
        rm -f "$STA_LOST_SINCE"
        return 0
    fi

    if [ ! -e "$STA_SEEN" ]; then
        log "$STA_IFACE does not exist (yet), retrying."
        sleep 10
        exit 1
    fi

    local now lost
    now="$(date +%s)"
    [ -s "$STA_LOST_SINCE" ] || echo "$now" > "$STA_LOST_SINCE"
    lost=$(( now - $(cat "$STA_LOST_SINCE") ))
    log "$STA_IFACE disappeared ${lost} s ago (WiFi driver/firmware failure)."
    if [ "$lost" -ge "$STA_LOST_REBOOT_S" ]; then
        log "Rebooting to power-cycle the WiFi chip."
        # Save the RAM journal first, it holds the driver error
        /usr/libexec/gateway-os/journal-sync || true
        systemctl reboot
    fi
    sleep 30
    exit 1
}

cleanup() {
    [ -f "$PORTAL_PID"  ] && kill "$(cat "$PORTAL_PID")"  2>/dev/null; rm -f "$PORTAL_PID"
    [ -f "$DNSMASQ_PID" ] && kill "$(cat "$DNSMASQ_PID")" 2>/dev/null; rm -f "$DNSMASQ_PID"
    killall hostapd 2>/dev/null || true
    ip addr flush dev "$AP_IFACE" 2>/dev/null || true
    ip link set "$AP_IFACE" down 2>/dev/null || true
    iw dev "$AP_IFACE" del 2>/dev/null || true
}
trap cleanup EXIT

create_ap_iface() {
    [ -e "/sys/class/net/$AP_IFACE" ] && return 0
    iw dev "$STA_IFACE" interface add "$AP_IFACE" type __ap
    # Own, locally administered MAC address (bit 1 of the first byte set):
    # brcmfmac gives the virtual interface the MAC of wlan0 otherwise
    local mac first
    mac="$(cat "/sys/class/net/$STA_IFACE/address")"
    first=$(( 0x${mac%%:*} | 0x02 ))
    ip link set "$AP_IFACE" address "$(printf '%02x' "$first"):${mac#*:}"
}

scan_networks() {
    log "Scanning for WiFi networks on $STA_IFACE..."
    # The first scan after the boot often comes back empty
    local try
    for try in 1 2 3; do
        nmcli dev wifi rescan ifname "$STA_IFACE" 2>/dev/null || true
        sleep 2
        nmcli -t -f SSID dev wifi list ifname "$STA_IFACE" 2>/dev/null | grep -q . && break
    done
    nmcli -t -e no -f SSID dev wifi list ifname "$STA_IFACE" 2>/dev/null \
        | grep -v '^--$' | grep -v '^$' | sort -u \
        | python3 -c "
import sys, json
ssids = [l.strip() for l in sys.stdin if l.strip()]
print(json.dumps(ssids))
" > "$SCAN_CACHE" 2>/dev/null || echo "[]" > "$SCAN_CACHE"
    log "Found $(python3 -c "import json; print(len(json.load(open('$SCAN_CACHE'))))" 2>/dev/null || echo 0) networks."
}

start_ap_mode() {
    log "Starting AP mode on $AP_IFACE (SSID: Gateway-Setup)..."
    create_ap_iface
    ip link set "$AP_IFACE" up
    ip addr add "${AP_IP}/24" dev "$AP_IFACE"

    hostapd -B /etc/hostapd/hostapd.conf
    log "hostapd started."

    dnsmasq --conf-file=/etc/dnsmasq-captive.conf --pid-file="$DNSMASQ_PID"
    log "dnsmasq started."

    python3 /usr/bin/captive-portal &
    echo $! > "$PORTAL_PID"
    log "Captive portal at http://${AP_IP}/"

    wait "$(cat "$PORTAL_PID")" 2>/dev/null || true
    log "Captive portal exited."
}

# timesyncd may have resolved its NTP servers while the captive portal's
# dnsmasq answered every name with the AP address: once connected, let it
# resolve them again if the clock is still not synchronized.
resync_time() {
    [ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" = "yes" ] && return 0
    systemctl try-restart systemd-timesyncd.service 2>/dev/null || true
}

# Wired gateway: with a default route over Ethernet and a finished setup (admin
# password set) the open access point is not needed. NetworkManager keeps
# trying a saved WiFi profile by itself.
wait_while_wired() {
    [ -e "$ADMIN_FILE" ] || return 0
    [ -n "$(ip route show default dev "$ETH_IFACE" 2>/dev/null)" ] || return 0
    log "Connected over $ETH_IFACE and already set up, no access point."
    while [ -n "$(ip route show default dev "$ETH_IFACE" 2>/dev/null)" ]; do
        nmcli -t -f GENERAL.STATE dev show "$STA_IFACE" 2>/dev/null | grep -q "100 (connected)" && break
        sleep 15
    done
    exit 1
}

check_sta_iface

# Left over if the portal was stopped while it tested a connection
nmcli con delete wifi-client-test >/dev/null 2>&1 || true

# Scan first, before the AP interface exists
scan_networks

# Already connected under whatever profile name (e.g. set up manually via
# `nmcli device wifi connect <SSID>`, which names the profile after the
# SSID, not any name this script controls) - nothing to do but watch it.
active_con="$(nmcli -t -f GENERAL.CONNECTION dev show "$STA_IFACE" 2>/dev/null | cut -d: -f2-)"
if [ -n "$active_con" ] && [ "$active_con" != "--" ]; then
    log "Already connected via profile '$active_con'."
    resync_time
    while nmcli -t -f GENERAL.STATE dev show "$STA_IFACE" 2>/dev/null \
            | grep -q "100 (connected)"; do
        sleep 15
    done
    log "WiFi connection lost."
    exit 1
fi

# Not connected - try any saved WiFi profile, regardless of its name.
saved_con="$(nmcli -t -f NAME,TYPE con show 2>/dev/null | awk -F: '$2 == "802-11-wireless" {print $1; exit}')"
if [ -n "$saved_con" ]; then
    log "Saved WiFi profile '$saved_con' found, connecting via NM..."
    if nmcli con up "$saved_con" 2>/dev/null; then
        log "WiFi connected."
        resync_time
        while nmcli -t -f GENERAL.STATE dev show "$STA_IFACE" 2>/dev/null \
                | grep -q "100 (connected)"; do
            sleep 15
        done
        log "WiFi connection lost."
        exit 1
    fi
    log "Failed to connect — falling back to captive portal."
fi

wait_while_wired

log "No WiFi connection — starting captive portal."
start_ap_mode
