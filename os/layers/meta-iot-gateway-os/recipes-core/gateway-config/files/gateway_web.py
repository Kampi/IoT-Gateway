#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

"""
Device settings of the gateway in the LAN: https://<gateway ID>.local
(README "Web page"). The first visit sets the admin password, after that every
page needs a login. The Wi-Fi is set up by captive-portal.
"""

import json
import os
import re
import secrets
import socket
import ssl
import subprocess
import sys
import threading
import time
from html import escape
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import gateway_config as config
import gateway_ui as ui

PORT = 443
MAX_BODY = 8192
SESSION_IDLE_S = 30 * 60
MAX_SESSIONS = 20
WRONG_PASSWORD_DELAY_S = 2
BACKUP_KEY = "/etc/gateway-backup/id_ed25519.pub"
BACKUP_STATE = "/var/lib/gateway-backup"

NAV = (
    ("/", "Overview"),
    ("/mqtt", "MQTT"),
    ("/homeassistant", "Home Assistant"),
    ("/updates", "Updates"),
    ("/backup", "Backup"),
    ("/thread", "Thread"),
    ("/logs", "Logs"),
    ("/security", "Security"),
)

SERVICES = (
    ("zigbee2mqtt", "Zigbee (Zigbee2MQTT)"),
    ("otbr-agent", "Thread (Border Router)"),
    ("lora-packet-forwarder", "LoRaWAN (Packet Forwarder)"),
    ("chirpstack-gateway-bridge", "LoRaWAN (ChirpStack Bridge)"),
    ("theengs-gateway", "Bluetooth LE (Theengs)"),
    ("wmbusmeters", "Wireless M-Bus"),
    ("espnow2mqtt", "ESP-NOW"),
    ("gateway-telemetry", "Home Assistant telemetry"),
    ("gateway-io", "GPIO header"),
)

# Page "Logs": name in the form -> label, arguments of journalctl. Only these
# can be read, SERVICES are added below
LOGS = {
    "all": ("All messages", ()),
    "kernel": ("Kernel", ("-k",)),
    "wifi-setup": ("Wi-Fi setup", ("-u", "wifi-setup.service")),
    "networkmanager": ("Network (NetworkManager)", ("-u", "NetworkManager.service")),
    "gateway-backup": ("Backup", ("-u", "gateway-backup.service")),
    "rauc": ("Updates (RAUC)", ("-u", "rauc.service")),
    "gateway-health-check": ("Health check after an update", ("-u", "gateway-health-check.service")),
    "gateway-web": ("This web page", ("-u", "gateway-web.service")),
}
LOGS.update({name: (label, ("-u", f"{name}.service")) for name, label in SERVICES})
LOG_LINES = ("100", "300", "1000")
LOG_LINE_LENGTH = 1000
# Colors of the services and other control characters
LOG_CONTROL = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|[^\S\n\t ]|[\x00-\x08\x0b-\x1f\x7f-\x9f]")

STATES = {
    "active": ("ok", "running"),
    "failed": ("err", "failed"),
    "activating": ("warn", "starting"),
    "deactivating": ("warn", "stopping"),
    "reloading": ("ok", "running"),
}

NEW_PASSWORD = 'autocomplete="new-password" minlength="8" required'
PLAIN_TEXT = 'autocapitalize="none" autocorrect="off" spellcheck="false" autocomplete="off"'


class Sessions:
    """Logged in browsers, only in memory: a restart logs everybody out."""

    def __init__(self):
        self._lock = threading.Lock()
        self._sessions = {}

    def create(self) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            while len(self._sessions) >= MAX_SESSIONS:
                self._sessions.pop(min(self._sessions, key=lambda key: self._sessions[key]["seen"]))
            self._sessions[token] = {"csrf": secrets.token_urlsafe(32), "seen": time.monotonic(), "flash": ("", "ok")}
        return token

    def get(self, token: str) -> dict | None:
        with self._lock:
            session = self._sessions.get(token)
            if not session:
                return None
            if time.monotonic() - session["seen"] > SESSION_IDLE_S:
                del self._sessions[token]
                return None
            session["seen"] = time.monotonic()
            return session

    def clear(self, token: str | None = None) -> None:
        """Logs one browser out, or all of them."""
        with self._lock:
            if token is None:
                self._sessions.clear()
            else:
                self._sessions.pop(token, None)


SESSIONS = Sessions()
# One password check at a time: slows down guessing over many connections
PASSWORD_LOCK = threading.Lock()


def check_login(password: str) -> bool:
    with PASSWORD_LOCK:
        if config.verify_admin_password(password):
            return True
        time.sleep(WRONG_PASSWORD_DELAY_S)
        return False


def first_password(form: dict) -> None:
    """Sets the admin password if there is none yet."""
    password = config.check_admin_password(form.get("password", ""))
    if password != form.get("repeat", ""):
        raise config.ConfigError("The passwords do not match.")
    with PASSWORD_LOCK:
        if config.admin_is_set():
            raise config.ConfigError("The admin password is already set.")
        config.save_admin_password(password)


# --- Status ---------------------------------------------------------------


def run(*command: str) -> str:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def read_file(path: str) -> str:
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


def service_states() -> dict:
    output = run("systemctl", "show", "-p", "Id,LoadState,ActiveState", *(f"{name}.service" for name, _ in SERVICES))
    states = {}
    for block in output.strip().split("\n\n"):
        values = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if values.get("LoadState") == "loaded":
            states[values["Id"].removesuffix(".service")] = values.get("ActiveState", "")
    return states


def addresses() -> list[str]:
    result = []
    try:
        interfaces = json.loads(run("ip", "-j", "-4", "addr", "show", "up"))
    except ValueError:
        return result
    for interface in interfaces:
        name = interface.get("ifname", "")
        if name.startswith(("eth", "wlan")):
            result += [f"{entry['local']} ({name})" for entry in interface.get("addr_info", [])]
    return result


def uptime() -> str:
    seconds = int(float((read_file("/proc/uptime") or "0").split()[0]))
    days, hours, minutes = seconds // 86400, seconds % 86400 // 3600, seconds % 3600 // 60
    return f"{days} days, {hours} h" if days else f"{hours} h {minutes} min"


def tag(kind: str, text: str) -> str:
    return f'<span class="tag {kind}">{escape(text)}</span>'


def table(rows) -> str:
    """rows: label (text), value (HTML)"""
    return "<table>" + "".join(f"<tr><td>{escape(k)}</td><td>{v}</td></tr>" for k, v in rows) + "</table>"


# --- Pages ----------------------------------------------------------------
# view(form) -> HTML of the page, form = values of a rejected form or {}
# save(form) -> message and its kind after the change, raises ConfigError


def form_html(session: dict, action: str, fields: str, button: str, plain: bool = False) -> str:
    kind = ' class="plain"' if plain else ""
    return (
        f'<form method="POST" action="{action}"><input type="hidden" name="csrf" value="{session["csrf"]}">'
        f'{fields}<button type="submit"{kind}>{escape(button)}</button></form>'
    )


def view_status(session: dict, form: dict) -> str:
    release = config.read_env("/etc/os-release")
    slot = re.search(r"rauc\.slot=(\S+)", read_file("/proc/cmdline"))
    mqtt = config.read_mqtt()
    problem = config.test_mqtt(mqtt, timeout=3) if mqtt["host"] else "No broker is set."
    states = service_states()
    services = [(label, tag(*STATES.get(states[name], ("off", "off")))) for name, label in SERVICES if name in states]
    broker = tag("err", "problem") if problem else tag("ok", "connected")
    details = f'<p class="hint">{escape(problem)}</p>' if problem else ""
    return (
        '<div class="card"><h1>Overview</h1>'
        + table(
            [
                ("Name", escape(config.read_settings()["GATEWAY_NAME"])),
                ("Version", escape(f"GatewayOS {release.get('VERSION_ID', '?')} ({release.get('BUILD_ID', '?')})")),
                ("System slot", escape(slot[1] if slot else "–")),
                ("Address", "<br>".join(map(escape, addresses())) or "–"),
                ("Uptime", uptime()),
                ("MQTT broker", f"{escape(mqtt['host'])}:{escape(str(mqtt['port']))} {broker}{details}"),
            ]
        )
        + '</div><div class="card"><h2>Services</h2>'
        + table(services)
        + '<p class="hint">Services without a connected radio module are off.</p></div>'
    )


def view_mqtt(session: dict, form: dict) -> str:
    current = {key: str(value) for key, value in config.read_mqtt().items()}
    values = {**current, **form}
    stored = "Leave empty to keep the stored password. " if current["password"] else ""
    return (
        '<div class="card"><h1>MQTT broker</h1>'
        '<p class="sub">Used by all services of the gateway. Home Assistant must use the same broker.</p>'
        + form_html(
            session,
            "/mqtt",
            ui.field("host", "Address", values["host"], hint="Host name or IP address", attrs=f"{PLAIN_TEXT} required")
            + ui.field("port", "Port", values["port"], attrs='inputmode="numeric" required')
            + ui.field("username", "User", values["username"], hint="Empty = no login", attrs=PLAIN_TEXT)
            + ui.field(
                "password",
                "Password",
                kind="password",
                hint=stored + "The gateway sends it to the broker without encryption (no TLS): "
                "use a password that is only for the broker.",
                attrs='autocomplete="new-password"',
            ),
            "Save and connect",
        )
        + "</div>"
    )


def save_mqtt(form: dict) -> tuple[str, str]:
    current = config.read_mqtt()
    settings = config.check_mqtt(
        form.get("host", ""), form.get("port", ""), form.get("username", ""), form.get("password", "")
    )
    if settings["username"] and not settings["password"]:
        # Never send the stored password to another broker or for another user
        if any(str(settings[key]) != str(current[key]) for key in ("host", "port", "username")):
            raise config.ConfigError("Please also enter the password for another broker or user.")
        settings["password"] = current["password"]
    config.save_mqtt(settings)
    config.restart_mqtt_services()
    problem = config.test_mqtt(settings)
    if problem:
        return f"Saved, but the connection does not work: {problem}", "warn"
    return "Saved. The broker is reachable, the services are restarting.", "ok"


def view_homeassistant(session: dict, form: dict) -> str:
    settings = config.read_settings()
    return (
        '<div class="card"><h1>Home Assistant</h1>'
        '<p class="sub">How the gateway appears in the MQTT integration.</p>'
        + form_html(
            session,
            "/homeassistant",
            ui.field("name", "Device name", form.get("name", settings["GATEWAY_NAME"]), attrs='maxlength="64" required')
            + ui.field(
                "prefix",
                "Discovery prefix",
                form.get("prefix", settings["GATEWAY_HA_DISCOVERY_PREFIX"]),
                hint="Must match the MQTT integration of Home Assistant, usually homeassistant. "
                "Entries with the old prefix stay on the broker until they are deleted there.",
                attrs=f"{PLAIN_TEXT} required",
            ),
            "Save",
        )
        + "</div>"
    )


def save_homeassistant(form: dict) -> tuple[str, str]:
    name = config.check_name(form.get("name", ""))
    prefix = config.check_prefix(form.get("prefix", ""))
    current = config.read_settings()
    values = {"GATEWAY_NAME": name}
    if prefix != current["GATEWAY_HA_DISCOVERY_PREFIX"]:
        values["GATEWAY_HA_DISCOVERY_PREFIX"] = prefix
    config.save_settings(values)
    if "GATEWAY_HA_DISCOVERY_PREFIX" in values:
        config.restart_mqtt_services()
    else:
        config.restart_telemetry()
    return "Saved.", "ok"


def view_updates(session: dict, form: dict) -> str:
    return (
        '<div class="card"><h1>Updates</h1>'
        '<p class="sub">New versions appear in Home Assistant and are installed from there. '
        "The gateway only accepts signed updates.</p>"
        + form_html(
            session,
            "/updates",
            ui.field(
                "url",
                "Update server",
                form.get("url", config.read_settings()["UPDATE_URL"]),
                hint="e.g. http://192.168.1.10 or the full address of the .raucb file. Empty = no updates",
                attrs=f'{PLAIN_TEXT} inputmode="url"',
            ),
            "Save",
        )
        + "</div>"
    )


def save_updates(form: dict) -> tuple[str, str]:
    url = config.check_update_url(form.get("url", ""))
    config.save_settings({"UPDATE_URL": url})
    config.restart_telemetry()
    return (f"Saved: {url}" if url else "Updates are off."), "ok"


def view_backup(session: dict, form: dict) -> str:
    remote = config.read_settings()["GATEWAY_BACKUP_REMOTE"]
    success = read_file(f"{BACKUP_STATE}/last-success")
    last = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(int(success))) if success.isdigit() else "none yet"
    running = run("systemctl", "is-active", "gateway-backup.service").strip() == "activating"
    result = read_file(f"{BACKUP_STATE}/last-result")
    state = (
        tag("warn", "running")
        if running
        else {"ok": tag("ok", "successful"), "failed": tag("err", "failed")}.get(result, tag("off", "–"))
    )
    test = form_html(session, "/backup/run", "", "Start backup now", plain=True) if remote else ""
    key = read_file(BACKUP_KEY)
    return (
        '<div class="card"><h1>Backup</h1>'
        '<p class="sub">Saves all settings and radio networks over SSH once a day. '
        "The archive also contains passwords.</p>"
        + form_html(
            session,
            "/backup",
            ui.field(
                "remote",
                "Destination",
                form.get("remote", remote),
                hint="e.g. backup@192.168.1.10:/volume1/backups/gateway/. Empty = no backup",
                attrs=PLAIN_TEXT,
            ),
            "Save",
        )
        + '</div><div class="card"><h2>Key of the gateway</h2>'
        "<p>Add it to <code>~/.ssh/authorized_keys</code> of the user on the destination:</p>"
        f"<pre>{escape(key or 'The key is created at the first start.')}</pre></div>"
        '<div class="card"><h2>Status</h2>'
        + table([("Last run", state), ("Last successful backup", escape(last))])
        + f"{test}</div>"
    )


def save_backup(form: dict) -> tuple[str, str]:
    remote = config.check_backup_remote(form.get("remote", ""))
    config.save_settings({"GATEWAY_BACKUP_REMOTE": remote})
    config.restart_telemetry()
    return ("Saved. Test it with “Start backup now”." if remote else "Backup is off."), "ok"


def run_backup(form: dict) -> tuple[str, str]:
    subprocess.run(["systemctl", "--no-block", "start", "gateway-backup.service"], check=True)
    return "Backup started. Reload the page after a few seconds.", "ok"


def view_thread(session: dict, form: dict) -> str:
    hosts = config.read_settings()["GATEWAY_FIREWALL_OTBR_REST_HOSTS"]
    warning = (
        ""
        if hosts
        else ui.message("At the moment, every device in the network can read the Thread network key.", "warn")
    )
    return (
        f'{warning}<div class="card"><h1>Thread</h1>'
        '<p class="sub">The interface of the border router (port 8081) also gives Home Assistant the '
        "network key. It has no login, so only allow Home Assistant here.</p>"
        + form_html(
            session,
            "/thread",
            ui.field(
                "hosts",
                "Allowed devices",
                form.get("hosts", hosts),
                hint="IP addresses or networks separated by spaces, also the IPv6 addresses of Home Assistant, "
                "e.g. 192.168.1.10 fd00::10. Empty = all",
                attrs=PLAIN_TEXT,
            ),
            "Save",
        )
        + "</div>"
    )


def save_thread(form: dict) -> tuple[str, str]:
    config.save_settings({"GATEWAY_FIREWALL_OTBR_REST_HOSTS": config.check_rest_hosts(form.get("hosts", ""))})
    config.reload_firewall()
    return "Saved. The firewall is updated.", "ok"


def read_log(name: str, lines: str, problems: bool) -> str:
    """Newest messages of an entry of LOGS first."""
    level = ("-p", "warning") if problems else ()
    output = run(
        *("journalctl", "--no-pager", "-q", "-a", "-r", "--no-hostname", "-o", "short-iso"),
        *LOGS[name][1],
        *level,
        "-n",
        lines,
    )
    return "\n".join(line[:LOG_LINE_LENGTH] for line in LOG_CONTROL.sub("", output).split("\n")).strip()


def select(name: str, label: str, options, selected: str) -> str:
    """options: value, text"""
    items = "".join(
        f'<option value="{escape(value)}"{" selected" if value == selected else ""}>{escape(text)}</option>'
        for value, text in options
    )
    return f'<label for="{name}">{escape(label)}</label><select id="{name}" name="{name}">{items}</select>'


def view_logs(session: dict, form: dict) -> str:
    """form = query of the address, unknown values fall back to the default."""
    name = form.get("log") if form.get("log") in LOGS else "all"
    lines = form.get("lines") if form.get("lines") in LOG_LINES else LOG_LINES[0]
    level = "problems" if form.get("level") == "problems" else "all"
    log = read_log(name, lines, level == "problems")
    return (
        '<div class="card"><h1>Logs</h1>'
        '<p class="sub">Messages of the gateway, the newest first, times in UTC. Check them for private data '
        "before you share them.</p>"
        '<form method="GET" action="/logs">'
        + select("log", "Source", ((key, label) for key, (label, _) in LOGS.items()), name)
        + select("level", "Messages", (("all", "All"), ("problems", "Only warnings and errors")), level)
        + select("lines", "Number", ((count, count) for count in LOG_LINES), lines)
        + '<button type="submit">Show</button></form></div>'
        f'<div class="card"><h2>{escape(LOGS[name][0])}</h2>'
        f'<pre class="log" tabindex="0">{escape(log or "No messages.")}</pre></div>'
    )


def view_security(session: dict, form: dict) -> str:
    return (
        '<div class="card"><h1>Change the admin password</h1>'
        '<p class="sub">Protects this page and the Wi-Fi setup.</p>'
        + form_html(
            session,
            "/security",
            ui.field("old", "Current password", kind="password", attrs='autocomplete="current-password" required')
            + ui.field("password", "New password", kind="password", hint="At least 8 characters", attrs=NEW_PASSWORD)
            + ui.field("repeat", "Repeat the new password", kind="password", attrs=NEW_PASSWORD),
            "Change password",
        )
        + '</div><div class="card"><h2>SSH access</h2>'
        '<p class="sub">Everybody with one of these keys has full access to the gateway (user root). '
        "There is no login with a password.</p>"
        + form_html(
            session,
            "/ssh",
            ui.textarea(
                "keys",
                "Public keys",
                form.get("keys", config.read_ssh_keys()),
                hint="One key per line, e.g. the content of ~/.ssh/id_ed25519.pub. Empty = remove all keys of this list",
                attrs=f'rows="4" {PLAIN_TEXT}',
            ),
            "Save keys",
        )
        + '</div><div class="card"><h2>Log out</h2>'
        + form_html(session, "/logout", "", "Log out", plain=True)
        + "</div>"
    )


def save_ssh(form: dict) -> tuple[str, str]:
    keys = config.check_ssh_keys(form.get("keys", ""))
    config.save_ssh_keys(keys)
    return (f"Saved, {len(keys)} SSH key(s)." if keys else "The SSH keys of this page are removed."), "ok"


def save_security(form: dict) -> tuple[str, str]:
    password = config.check_admin_password(form.get("password", ""))
    if password != form.get("repeat", ""):
        raise config.ConfigError("The new passwords do not match.")
    if not check_login(form.get("old", "")):
        raise config.ConfigError("The current password is wrong.")
    config.save_admin_password(password)
    return "The admin password is changed.", "ok"


VIEWS = {
    "/": view_status,
    "/mqtt": view_mqtt,
    "/homeassistant": view_homeassistant,
    "/updates": view_updates,
    "/backup": view_backup,
    "/thread": view_thread,
    "/logs": view_logs,
    "/security": view_security,
}

# Path -> action, page that shows the result
ACTIONS = {
    "/mqtt": (save_mqtt, "/mqtt"),
    "/homeassistant": (save_homeassistant, "/homeassistant"),
    "/updates": (save_updates, "/updates"),
    "/backup": (save_backup, "/backup"),
    "/backup/run": (run_backup, "/backup"),
    "/thread": (save_thread, "/thread"),
    "/security": (save_security, "/security"),
    "/ssh": (save_ssh, "/security"),
}
# One change at a time
ACTION_LOCK = threading.Lock()


def login_page(error: str = "") -> bytes:
    if config.admin_is_set():
        title, button, action = "Log in", "Log in", "/login"
        intro = "With the admin password of the gateway."
        fields = ui.field(
            "password", "Admin password", kind="password", attrs='autocomplete="current-password" required'
        )
    else:
        title, button, action = "Welcome", "Continue", "/setup"
        intro = "First set an admin password. It protects all settings, so keep it safe."
        fields = ui.field(
            "password", "Admin password", kind="password", hint="At least 8 characters", attrs=NEW_PASSWORD
        ) + ui.field("repeat", "Repeat the admin password", kind="password", attrs=NEW_PASSWORD)
    body = (
        f'{ui.message(error)}<div class="card"><h1>{title}</h1><p class="sub">{intro}</p>'
        f'<form method="POST" action="{action}">{fields}<button type="submit">{button}</button></form></div>'
    )
    return ui.page(title, body, socket.gethostname(), narrow=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "gateway-web"
    sys_version = ""
    # Handshake, request and keep-alive
    timeout = 30

    def log_message(self, fmt, *args):  # no access log
        pass

    def _send(self, status: int, body: bytes = b"", kind: str = "text/html; charset=utf-8", headers=()) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in (*ui.SECURITY_HEADERS.items(), *headers):
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _redirect(self, path: str, headers=()) -> None:
        self._send(303, headers=(("Location", path), *headers))

    def _token(self) -> str:
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        return cookie["session"].value if "session" in cookie else ""

    def _page(self, path: str, session: dict, form: dict | None = None, error: str = "") -> None:
        text, kind = (error, "err") if error else session["flash"]
        session["flash"] = ("", "ok")
        nav = "".join(
            f'<a href="{link}"{" class=on aria-current=page" if link == path else ""}>{escape(label)}</a>'
            for link, label in NAV
        )
        body = ui.message(text, kind) + VIEWS[path](session, form or {})
        self._send(200, ui.page(dict(NAV)[path], body, socket.gethostname(), nav))

    def _login(self) -> None:
        cookie = f"session={SESSIONS.create()}; Path=/; Secure; HttpOnly; SameSite=Strict"
        self._redirect("/", (("Set-Cookie", cookie),))

    def do_GET(self) -> None:
        url = urlparse(self.path)
        path = url.path
        if path in ui.ASSETS:
            kind, content = ui.ASSETS[path]
            self._send(200, content, kind)
            return
        session = SESSIONS.get(self._token())
        if not session or not config.admin_is_set():
            self._send(200, login_page())
        elif path == "/logs":
            # The only page with a query: a link must not fill in the other forms
            self._page(path, session, {key: values[0] for key, values in parse_qs(url.query).items()})
        elif path in VIEWS:
            self._page(path, session)
        else:
            self._redirect("/")

    def do_POST(self) -> None:
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > MAX_BODY:
            self.close_connection = True
            self._send(413)
            return
        body = self.rfile.read(int(length)).decode(errors="replace")
        form = {key: values[0] for key, values in parse_qs(body, keep_blank_values=True).items()}
        path = urlparse(self.path).path

        # Forms of other web pages
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):
            self._send(403)
            return

        if path == "/setup":
            try:
                first_password(form)
            except config.ConfigError as exc:
                self._send(200, login_page(str(exc)))
                return
            self._login()
            return
        if path == "/login":
            if check_login(form.get("password", "")):
                self._login()
            else:
                self._send(200, login_page("The admin password is wrong."))
            return

        token = self._token()
        session = SESSIONS.get(token)
        if not session or not config.admin_is_set():
            self._redirect("/")
            return
        if not secrets.compare_digest(form.pop("csrf", "").encode(), session["csrf"].encode()):
            self._send(403)
            return
        if path == "/logout":
            SESSIONS.clear(token)
            self._redirect("/")
            return
        if path not in ACTIONS:
            self._redirect("/")
            return

        action, page = ACTIONS[path]
        try:
            with ACTION_LOCK:
                flash = action(form)
        except config.ConfigError as exc:
            self._page(page, session, form, str(exc))
            return
        except Exception as exc:
            # Only the type: the message could contain a value of the form
            print(f"{path}: {type(exc).__name__}", file=sys.stderr, flush=True)
            self._page(page, session, form, "Saving failed, see the journal of the gateway for details.")
            return
        if path == "/security":
            # The new password logs out every other browser
            SESSIONS.clear()
            self._login()
            return
        session["flash"] = flash
        self._redirect(page)


class Server(ThreadingHTTPServer):
    address_family = socket.AF_INET6
    daemon_threads = True

    def server_bind(self) -> None:
        # IPv4 too
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

    def handle_error(self, request, client_address) -> None:
        """Broken connections and rejected certificates are normal."""
        error = sys.exc_info()[1]
        if not isinstance(error, (OSError, ssl.SSLError)):
            print(f"Request failed: {type(error).__name__}", file=sys.stderr, flush=True)


def main() -> None:
    os.umask(0o077)
    server = Server(("::", PORT), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(*config.certificate(socket.gethostname()))
    # The handshake runs in the thread of the connection, not in accept()
    server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    print(f"Listening on https://{socket.gethostname()}.local", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
