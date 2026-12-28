#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

"""
Captive portal web server for the Wi-Fi setup.

Listens on port 80. All DNS queries are redirected to this host by dnsmasq,
so OS captive-portal detection (iOS, Android, Windows) triggers automatically
and opens a browser pointing here.

Flow:
  1. User connects to "Gateway-Setup" AP.
  2. OS detects captive portal → opens browser.
  3. User selects SSID and enters password → POST /connect.
  4. The gateway connects while the access point stays up. The page reloads
     itself and shows the result: an error and the form, or the address of the
     device settings in the LAN (gateway-web).
  5. This process exits → wifi-setup.sh detects exit → systemd restarts the
     wifi-setup service, which finds the connection.

Everything else (MQTT broker, admin password, ...) is set in the LAN over
HTTPS: the access point is open and this page is plain HTTP. The access point
comes back when the Wi-Fi fails, so once there is an admin password (set in
gateway-web) a change of the Wi-Fi needs it.
"""

import json
import os
import socket
import subprocess
import sys
import threading
import time
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, "/usr/libexec/gateway-os")
import gateway_config  # noqa: E402
import gateway_ui as ui  # noqa: E402

LISTEN_PORT = 80
PORTAL_URL = "http://192.168.4.1/"
STA_IFACE = "@GATEWAY_WIFI_IFACE@"
STA_CON_NAME = "wifi-client"
# Only until the connection works, wifi-setup.sh ignores and removes it
TEST_CON_NAME = "wifi-client-test"
CONNECT_TIMEOUT_S = 45
SCAN_CACHE = "/run/wifi-scan-cache.json"
MAX_BODY = 8192
# Slows down guessing of the admin password (requests are handled one by one)
WRONG_PASSWORD_DELAY_S = 2
# The access point stays up this long: after the address was shown / at most
CLOSE_AFTER_SHOWN_S = 60
CLOSE_AFTER_CONNECT_S = 300

# These paths are fetched by OSes to detect captive portals.
# Return a redirect so the browser navigates to our portal.
DETECTION_PATHS = {
    "/generate_204",  # Android / Chrome
    "/hotspot-detect.html",  # iOS / macOS
    "/library/test/success.html",
    "/connecttest.txt",  # Windows
    "/ncsi.txt",
    "/redirect",  # Firefox
    "/success.txt",
}


class WifiSetup:
    """Connection attempt in the background, state for the page."""

    def __init__(self):
        self.lock = threading.Lock()
        self.state = "form"  # form, connecting, connected
        self.ssid = ""
        self.error = ""
        self.address = ""
        self.shown = False

    def start(self, ssid: str, password: str, hidden: bool) -> None:
        with self.lock:
            if self.state != "form":
                return
            self.state, self.ssid, self.error = "connecting", ssid, ""
        threading.Thread(target=self._run, args=(ssid, password, hidden), daemon=True).start()

    def _run(self, ssid: str, password: str, hidden: bool) -> None:
        # Let the browser load the waiting page: the access point may change
        # its channel to the one of the Wi-Fi
        time.sleep(2)
        try:
            error = connect(ssid, password, hidden)
        except Exception as exc:
            # Not str(exc): the nmcli command line contains the Wi-Fi password
            print(f"[captive-portal] Connecting failed: {type(exc).__name__}", file=sys.stderr, flush=True)
            error = "Setting up the Wi-Fi failed."
        with self.lock:
            self.error = error
            self.state = "form" if error else "connected"
            self.address = "" if error else sta_address()
        if not error:
            print("[captive-portal] Wi-Fi connected", flush=True)
            exit_after(CLOSE_AFTER_CONNECT_S)

    def show_result(self) -> None:
        """The success page was sent."""
        with self.lock:
            if self.shown:
                return
            self.shown = True
        exit_after(CLOSE_AFTER_SHOWN_S)


def exit_after(seconds: float) -> None:
    timer = threading.Timer(seconds, os._exit, args=[0])
    timer.daemon = True
    timer.start()


def nmcli(*args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, LC_ALL="C")
    return subprocess.run(["nmcli", *args], capture_output=True, text=True, env=env, timeout=CONNECT_TIMEOUT_S + 15)


def connect(ssid: str, password: str, hidden: bool) -> str:
    """Connects with a new profile and replaces the old one if that works.
    Returns "" or the problem."""
    nmcli("con", "delete", TEST_CON_NAME)
    security = ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", password] if password else []
    added = nmcli(
        *("con", "add", "type", "wifi", "ifname", STA_IFACE, "con-name", TEST_CON_NAME),
        *("wifi.ssid", ssid, "wifi.hidden", "yes" if hidden else "no"),
        *security,
        *("ipv4.method", "auto"),
        # IPv6 is required: the Wi-Fi interface is the Thread backbone (OTBR_INFRA_IFACE),
        # border routing and Matter need IPv6 on it
        *("ipv6.method", "auto"),
        *("connection.autoconnect", "no", "connection.autoconnect-priority", "20"),
    )
    if added.returncode:
        return "The Wi-Fi password or the name is invalid."

    result = nmcli("-w", str(CONNECT_TIMEOUT_S), "con", "up", TEST_CON_NAME)
    if result.returncode:
        nmcli("con", "delete", TEST_CON_NAME)
        output = (result.stdout + result.stderr).lower()
        if "secrets were required" in output:
            return "The Wi-Fi password is wrong."
        if "could not be found" in output:
            return "The Wi-Fi was not found."
        if "ip configuration" in output:
            return "Connected, but the Wi-Fi does not assign an IP address."
        return "The connection failed. Please check the password and the reception."

    nmcli("con", "delete", STA_CON_NAME)
    renamed = nmcli("con", "modify", TEST_CON_NAME, "connection.id", STA_CON_NAME, "connection.autoconnect", "yes")
    return "The Wi-Fi could not be saved." if renamed.returncode else ""


def sta_address() -> str:
    output = nmcli("-g", "IP4.ADDRESS", "dev", "show", STA_IFACE).stdout
    return output.split("|")[0].split("/")[0].strip()


SETUP = WifiSetup()


def _ssid_options(selected: str) -> str:
    try:
        with open(SCAN_CACHE) as f:
            ssids = json.load(f)
    except (OSError, ValueError):
        ssids = []
    options = []
    for ssid in ssids:
        # The names come from the radio: escape them
        mark = " selected" if ssid == selected else ""
        options.append(f'<option value="{escape(ssid)}"{mark}>{escape(ssid)}</option>')
    options.append('<option value="">Other network …</option>')
    return "".join(options)


def form_page(error: str = "", form: dict | None = None) -> bytes:
    """form = values of a rejected form (passwords are not repeated)."""
    form = form or {}
    admin = ""
    if gateway_config.admin_is_set():
        admin = ui.field(
            "admin_password",
            "Admin password of the gateway",
            kind="password",
            attrs='autocomplete="current-password" required',
        )
    fields = (
        '<label for="ssid">Network</label>'
        f'<select id="ssid" name="ssid">{_ssid_options(form.get("ssid", SETUP.ssid))}</select>'
        + ui.field(
            "other",
            "Name of the other network",
            form.get("other", ""),
            hint="Only if it is not in the list",
            attrs='maxlength="32" autocapitalize="none" autocomplete="off"',
        )
        + ui.field(
            "password", "Wi-Fi password", kind="password", attrs='maxlength="63" autocomplete="off"', reveal=True
        )
        + admin
    )
    body = (
        f'{ui.message(error)}<div class="card"><h1>Set up the Wi-Fi</h1>'
        '<p class="sub">Step 1 of 2: Connect the gateway to your network.</p>'
        f'<form method="POST" action="/connect">{fields}<button type="submit">Connect</button></form></div>'
    )
    return ui.page("Set up the Wi-Fi", body, "Setup", narrow=True)


def waiting_page() -> bytes:
    body = (
        '<div class="card"><h1>Testing the connection …</h1>'
        f"<p>The gateway connects to <b>{escape(SETUP.ssid)}</b>. This takes up to a minute.</p>"
        '<p class="hint">Stay connected to “Gateway-Setup”. If the connection drops, connect again and '
        f"open {PORTAL_URL}</p></div>"
    )
    return ui.page("Testing the connection", body, "Setup", narrow=True, refresh=4)


def connected_page() -> bytes:
    name = f"https://{socket.gethostname()}.local"
    address = f'<p class="address">https://{escape(SETUP.address)}</p>' if SETUP.address else ""
    body = (
        f"{ui.message('The gateway is connected to ' + SETUP.ssid + '.', 'ok')}"
        '<div class="card"><h1>Continue in your own network</h1>'
        '<p class="sub">Step 2 of 2: Set the admin password and the MQTT broker.</p>'
        f"<p>Connect this device to <b>{escape(SETUP.ssid)}</b> again and open one of the addresses in the browser:</p>"
        f'<p class="address">{escape(name)}</p>{address}'
        '<p class="hint">The browser warns about the certificate because the gateway issued it itself. This is '
        "normal. “Gateway-Setup” switches off soon, so write down the address.</p></div>"
    )
    return ui.page("Connected", body, "Setup", narrow=True)


def start_setup(form: dict) -> None:
    """Checks the form and starts the connection, raises ConfigError."""
    if gateway_config.admin_is_set() and not gateway_config.verify_admin_password(form.get("admin_password", "")):
        time.sleep(WRONG_PASSWORD_DELAY_S)
        raise gateway_config.ConfigError("The admin password is wrong.")
    other = form.get("other", "").strip()
    ssid = other or form.get("ssid", "")
    password = form.get("password", "")
    if not ssid or len(ssid.encode()) > 32:
        raise gateway_config.ConfigError("Please select a network or enter its name.")
    if password and not 8 <= len(password.encode()) <= 63:
        raise gateway_config.ConfigError("The Wi-Fi password has 8 to 63 characters.")
    SETUP.start(ssid, password, hidden=bool(other))


class PortalHandler(BaseHTTPRequestHandler):
    # An idle connection must not block the page for others
    timeout = 10

    def log_message(self, fmt, *args):  # suppress access log
        pass

    def _send(self, body: bytes, kind: str = "text/html; charset=utf-8") -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in ui.SECURITY_HEADERS.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, status: int = 302) -> None:
        self.send_response(status)
        self.send_header("Location", PORTAL_URL)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in DETECTION_PATHS:
            # Captive-portal detection: redirect to portal root
            self._redirect()
        elif path in ui.ASSETS:
            kind, content = ui.ASSETS[path]
            self._send(content, kind)
        elif SETUP.state == "connecting":
            self._send(waiting_page())
        elif SETUP.state == "connected":
            self._send(connected_page())
            SETUP.show_result()
        else:
            self._send(form_page(SETUP.error))

    def do_POST(self) -> None:
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > MAX_BODY:
            self.send_error(413)
            return
        body = self.rfile.read(int(length)).decode(errors="replace")
        form = {key: values[0] for key, values in parse_qs(body, keep_blank_values=True).items()}
        try:
            start_setup(form)
        except gateway_config.ConfigError as exc:
            self._send(form_page(str(exc), form))
            return
        self._redirect(303)


if __name__ == "__main__":
    server = HTTPServer(("0.0.0.0", LISTEN_PORT), PortalHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)
