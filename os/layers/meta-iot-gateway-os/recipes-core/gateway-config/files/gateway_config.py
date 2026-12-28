#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

"""
Application settings of the gateway that are changed on the device instead of
in the image (README "Configuration on the gateway").

Used as module by the web pages (captive-portal, gateway-web) and on the
command line:

  gateway-config show             settings (without the password)
  gateway-config set-mqtt HOST [--port PORT] [--username USER] [--no-restart]
                                  the password is read from stdin / the terminal
  gateway-config admin-password   set the password of the web pages
  gateway-config reset-admin      remove it, the web page asks for a new one

The settings are in /etc (overlay on DATA): they survive OTA updates and are
part of the backup. SETTINGS_FILE only holds the values that were changed here,
the units load it after their own file in /etc/default.
"""

import argparse
import base64
import binascii
import getpass
import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import shlex
import socket
import subprocess
import sys
import tempfile

MQTT_CONF = "/etc/default/gateway-mqtt"
MQTT_LOGIN = "/usr/libexec/gateway-os/mqtt-login"
CONFIG_DIR = "/etc/gateway-config"
ADMIN_FILE = CONFIG_DIR + "/admin"
SETTINGS_FILE = CONFIG_DIR + "/settings.env"
# Also read by sshd (AuthorizedKeysFile, ssh.conf)
SSH_KEYS_FILE = CONFIG_DIR + "/authorized_keys"
MACHINE = "@MACHINE@"

# Settings of SETTINGS_FILE and the file with the default of the image
SETTINGS = {
    "GATEWAY_NAME": "/etc/default/gateway-telemetry",
    "GATEWAY_HA_DISCOVERY_PREFIX": "",
    "UPDATE_URL": "/etc/default/gateway-telemetry",
    "GATEWAY_BACKUP_REMOTE": "/etc/default/gateway-backup",
    "GATEWAY_FIREWALL_OTBR_REST_HOSTS": "/etc/default/gateway-firewall",
}
ADMIN_MIN_LENGTH = 8
SSH_KEY_TYPES = (
    "ssh-ed25519",
    "sk-ssh-ed25519@openssh.com",
    "ecdsa-sha2-nistp256",
    "ecdsa-sha2-nistp384",
    "ecdsa-sha2-nistp521",
    "sk-ecdsa-sha2-nistp256@openssh.com",
    "ssh-rsa",
)
SSH_MAX_KEYS = 10

# Characters systemd (EnvironmentFile=) and sh treat differently inside of
# double quotes, same rule as in the gateway-mqtt recipe
FORBIDDEN = '"\\$`'
HOST_LABEL = re.compile(r"(?!-)[A-Za-z0-9_-]{1,63}(?<!-)")
SCRYPT = {"n": 2**14, "r": 8, "p": 1}

MQTT_HEADER = """\
# MQTT broker of all services (README "MQTT"), written by gateway-config.
# Values in double quotes, without ", \\, $ and `. After a manual change:
# /usr/libexec/gateway-os/mqtt-login restart

"""


class ConfigError(ValueError):
    """Invalid setting, the message is shown to the user."""


def _write_private(path: str, content: str) -> None:
    """Replaces the file atomically, only readable by root."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_env(path: str) -> dict:
    """KEY="value" file as written for systemd (EnvironmentFile=)."""
    values = {}
    try:
        with open(path) as f:
            for line in f:
                key, separator, value = line.strip().partition("=")
                if not separator or key.startswith("#"):
                    continue
                try:
                    values[key.strip()] = " ".join(shlex.split(value))
                except ValueError:
                    continue
    except OSError:
        pass
    return values


def read_settings() -> dict:
    """The settings in effect: SETTINGS_FILE, else the default of the image."""
    changed = read_env(SETTINGS_FILE)
    values = {}
    for key, path in SETTINGS.items():
        default = read_env(path).get(key, "") if path else ""
        values[key] = changed.get(key, default)
    if not values["GATEWAY_HA_DISCOVERY_PREFIX"]:
        values["GATEWAY_HA_DISCOVERY_PREFIX"] = (
            read_env("/etc/default/gateway-telemetry").get("HA_DISCOVERY_PREFIX") or "homeassistant"
        )
    return values


def save_settings(values: dict) -> None:
    """Merges checked values into SETTINGS_FILE."""
    changed = {key: value for key, value in read_env(SETTINGS_FILE).items() if key in SETTINGS}
    changed.update({key: values[key] for key in values if key in SETTINGS})
    lines = "".join(f'{key}="{value}"\n' for key, value in sorted(changed.items()))
    _write_private(SETTINGS_FILE, "# Written by gateway-config, wins over the files in /etc/default\n" + lines)


def check_name(name: str) -> str:
    name = _check_text("Device name", name.strip())
    if not 0 < len(name) <= 64:
        raise ConfigError("Device name: enter 1 to 64 characters.")
    return name


def check_prefix(prefix: str) -> str:
    prefix = prefix.strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*", prefix) or len(prefix) > 64:
        raise ConfigError("Discovery prefix: only letters, digits, - _ and / between the levels.")
    return prefix


def check_update_url(url: str) -> str:
    """Server (the bundle has a fixed path) or the whole URL of a bundle, empty = off."""
    url = url.strip()
    if not url:
        return ""
    match = re.fullmatch(r"https?://(\[[0-9A-Fa-f:.]+\]|[^/:@\[\]]+)(?::([0-9]+))?(/[A-Za-z0-9._~%/-]*)?", url)
    if not match:
        raise ConfigError("Update server: enter an address with http:// or https://.")
    check_host(match[1])
    if match[2]:
        check_port(match[2])
    if not url.endswith(".raucb"):
        url = f"{url.rstrip('/')}/bundles/gateway-os-bundle-{MACHINE}.raucb"
    return url


def check_backup_remote(remote: str) -> str:
    """user@host:/path for rsync over SSH, empty = off."""
    remote = remote.strip()
    if not remote:
        return ""
    match = re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*@(\[[0-9A-Fa-f:.]+\]|[^:@\[\]]+):(/[A-Za-z0-9._/-]*)", remote)
    if not match:
        raise ConfigError(
            "Backup destination: use the format user@host:/path/ (path without spaces and special characters)."
        )
    check_host(match[1])
    return remote


def check_rest_hosts(hosts: str) -> str:
    """IPv4/IPv6 addresses or prefixes, separated by spaces, commas or lines."""
    result = []
    for host in re.split(r"[\s,]+", hosts.strip()):
        if not host:
            continue
        try:
            network = ipaddress.ip_network(host, strict=False)
        except ValueError:
            raise ConfigError(f"Thread: {host[:60]} is neither an IP address nor a network.") from None
        if "%" in host:
            raise ConfigError("Thread: enter addresses without an interface (%...).")
        single = network.prefixlen == network.max_prefixlen
        result.append(str(network.network_address) if single else str(network))
    return " ".join(dict.fromkeys(result))


def check_ssh_keys(text: str) -> list[str]:
    """Public keys, one per line: "<type> <base64> [comment]". No options
    (command=, from=, ...), the comment only keeps harmless characters."""
    if "PRIVATE KEY" in text or "PuTTY-User-Key-File" in text:
        raise ConfigError("SSH key: this is a private key. Keep it secret and enter the public key (.pub).")
    keys = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        kind, _, rest = line.partition(" ")
        encoded, _, comment = rest.strip().partition(" ")
        try:
            data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            data = b""
        # The key starts with the length and the name of its type
        name = kind.encode()
        if kind not in SSH_KEY_TYPES or not data.startswith(len(name).to_bytes(4, "big") + name) or len(data) < 50:
            raise ConfigError("SSH key: enter one public key per line, e.g. ssh-ed25519 AAAA... name")
        comment = re.sub(r"[^A-Za-z0-9@._ -]", "", comment)[:64].strip()
        keys[encoded] = f"{kind} {encoded} {comment}".strip()
    if len(keys) > SSH_MAX_KEYS:
        raise ConfigError(f"SSH key: at most {SSH_MAX_KEYS} keys.")
    return list(keys.values())


def read_ssh_keys() -> str:
    try:
        with open(SSH_KEYS_FILE) as f:
            return f.read()
    except OSError:
        return ""


def save_ssh_keys(keys: list[str]) -> None:
    """Keys of check_ssh_keys(), sshd reads the file at every login."""
    _write_private(SSH_KEYS_FILE, "".join(f"{key}\n" for key in keys))


def check_host(host: str) -> str:
    host = host.strip()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    labels = host.removesuffix(".").split(".")
    # Only digits and dots, but no IPv4 address: a typo, not a name
    if len(host) > 253 or labels[-1].isdigit() or not all(HOST_LABEL.fullmatch(label) for label in labels):
        raise ConfigError("Address: enter only a host name or an IP address, without mqtt:// and port.")
    return host


def check_port(port) -> int:
    text = str(port).strip() or "1883"
    if not re.fullmatch(r"[0-9]{1,5}", text) or not 0 < int(text) < 65536:
        raise ConfigError("Port: enter a number from 1 to 65535.")
    return int(text)


def _check_text(name: str, value: str) -> str:
    if any(c in FORBIDDEN or not c.isprintable() for c in value):
        raise ConfigError(f'{name}: the characters " \\ $ ` and control characters are not allowed.')
    return value


def check_mqtt(host: str, port="1883", username: str = "", password: str = "") -> dict:
    """Validated MQTT settings, raises ConfigError."""
    username = _check_text("MQTT user", username.strip())
    password = _check_text("MQTT password", password)
    if password and not username:
        raise ConfigError("The MQTT user is missing.")
    return {"host": check_host(host), "port": check_port(port), "username": username, "password": password}


def save_mqtt(settings: dict) -> None:
    """Writes the settings of check_mqtt()."""
    _write_private(
        MQTT_CONF,
        MQTT_HEADER + f'GATEWAY_MQTT_HOST="{settings["host"]}"\n'
        f'GATEWAY_MQTT_PORT="{settings["port"]}"\n'
        f'GATEWAY_MQTT_USERNAME="{settings["username"]}"\n'
        f'GATEWAY_MQTT_PASSWORD="{settings["password"]}"\n',
    )


def read_mqtt() -> dict:
    """Broker in effect. build = True: address of the image (gateway-telemetry)."""
    values = read_env(MQTT_CONF)
    host = values.get("GATEWAY_MQTT_HOST", "")
    port = values.get("GATEWAY_MQTT_PORT", "")
    if not host:
        telemetry = read_env("/etc/default/gateway-telemetry")
        host, port = telemetry.get("MQTT_HOST", ""), telemetry.get("MQTT_PORT", "")
    return {
        "host": host,
        "port": port or "1883",
        "username": values.get("GATEWAY_MQTT_USERNAME", ""),
        "password": values.get("GATEWAY_MQTT_PASSWORD", ""),
        "build": not values.get("GATEWAY_MQTT_HOST"),
    }


def test_mqtt(settings: dict, timeout: float = 4) -> str:
    """Logs in to the broker once (MQTT 3.1.1), returns "" or the problem."""

    def text(value: str) -> bytes:
        data = value.encode()
        return len(data).to_bytes(2, "big") + data

    flags = 0x02  # clean session
    payload = text("gateway-config-" + secrets.token_hex(4))
    if settings["username"]:
        flags |= 0xC0
        payload += text(settings["username"]) + text(settings["password"])
    body = text("MQTT") + bytes([4, flags, 0, 30]) + payload
    length, size = len(body), b""
    while True:
        length, digit = divmod(length, 128)
        size += bytes([digit | (0x80 if length else 0)])
        if not length:
            break
    try:
        with socket.create_connection((settings["host"], int(settings["port"])), timeout) as connection:
            connection.sendall(b"\x10" + size + body)
            answer = b""
            while len(answer) < 4:
                data = connection.recv(4 - len(answer))
                if not data:
                    return "The other side closed the connection."
                answer += data
            if answer[0] != 0x20:
                return "The other side is not an MQTT broker."
            if answer[3] in (4, 5):
                return "The broker rejects the user or the password."
            if answer[3]:
                return f"The broker rejects the connection (code {answer[3]})."
            connection.sendall(b"\xe0\x00")
            return ""
    except socket.gaierror:
        return "The name of the broker is unknown."
    except TimeoutError:
        return "The broker does not answer."
    except OSError as exc:
        return f"The broker is not reachable ({exc.strerror or 'connection error'})."


def restart_mqtt_services() -> None:
    """Restarts the clients of the broker without waiting for them."""
    subprocess.run([MQTT_LOGIN, "restart", "--no-block"], check=True, stdout=subprocess.DEVNULL)


def restart_telemetry() -> None:
    subprocess.run(["systemctl", "--no-block", "try-restart", "gateway-telemetry.service"], check=True)


def reload_firewall() -> None:
    subprocess.run(["systemctl", "reload", "gateway-firewall.service"], check=True, timeout=30)


def certificate(hostname: str) -> tuple[str, str]:
    """Self-signed certificate of the web page (certificate, key), created at
    the first start and again before it expires or for a new host name."""
    cert, key = CONFIG_DIR + "/tls.crt", CONFIG_DIR + "/tls.key"
    name = f"{hostname}.local"
    if os.path.exists(cert) and os.path.exists(key):
        # 30 days left and the right name?
        checks = (["-checkend", str(30 * 86400)], ["-checkhost", name])
        results = [
            subprocess.run(["openssl", "x509", "-in", cert, "-noout", *check], capture_output=True, text=True)
            for check in checks
        ]
        if results[0].returncode == 0 and "does match" in results[1].stdout:
            return cert, key
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CONFIG_DIR) as tmp:
        with open(f"{tmp}/cnf", "w") as f:
            f.write(
                "[req]\nprompt=no\ndistinguished_name=dn\nx509_extensions=ext\n"
                f"[dn]\nCN={name}\n"
                "[ext]\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                f"extendedKeyUsage=serverAuth\nsubjectAltName=DNS:{name},DNS:{hostname}\n"
            )
        # 820 days: Apple devices reject certificates that are valid longer
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes"]
            + ["-days", "820", "-config", f"{tmp}/cnf", "-keyout", f"{tmp}/key", "-out", f"{tmp}/crt"],
            check=True,
            capture_output=True,
        )
        os.chmod(f"{tmp}/key", 0o600)
        os.replace(f"{tmp}/key", key)
        os.replace(f"{tmp}/crt", cert)
    return cert, key


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, dklen=32, **SCRYPT)


def admin_is_set() -> bool:
    return os.path.exists(ADMIN_FILE)


def check_admin_password(password: str) -> str:
    if len(password) < ADMIN_MIN_LENGTH:
        raise ConfigError(f"Admin password: at least {ADMIN_MIN_LENGTH} characters.")
    return password


def save_admin_password(password: str) -> None:
    salt = secrets.token_bytes(16)
    digest = _hash(check_admin_password(password), salt)
    _write_private(ADMIN_FILE, f"scrypt:{salt.hex()}:{digest.hex()}\n")


def verify_admin_password(password: str) -> bool:
    """False for a damaged file too: it must not open the web page."""
    try:
        with open(ADMIN_FILE) as f:
            scheme, salt, digest = f.read().strip().split(":")
        return scheme == "scrypt" and hmac.compare_digest(_hash(password, bytes.fromhex(salt)), bytes.fromhex(digest))
    except (OSError, ValueError):
        return False


def _read_password(prompt: str) -> str:
    if sys.stdin.isatty():
        return getpass.getpass(prompt)
    return sys.stdin.readline().rstrip("\n")


def main() -> int:
    parser = argparse.ArgumentParser(prog="gateway-config", description="Application settings of the gateway")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("show", help="show the settings")
    mqtt = commands.add_parser("set-mqtt", help="set the MQTT broker of all services")
    mqtt.add_argument("host", help="host name or IP address")
    mqtt.add_argument("--port", default="1883")
    mqtt.add_argument("--username", default="", help="empty = anonymous, else the password is read from stdin")
    mqtt.add_argument("--no-restart", action="store_true", help="do not restart the services")
    commands.add_parser("admin-password", help="set the password of the web pages (read from stdin)")
    commands.add_parser("reset-admin", help="remove the password of the web pages")
    args = parser.parse_args()

    try:
        if args.command == "show":
            mqtt = read_mqtt()
            print(f"MQTT broker:      {mqtt['host']}:{mqtt['port']}{' (build setting)' if mqtt['build'] else ''}")
            print(f"MQTT user:        {mqtt['username'] or '(anonymous)'}")
            settings = read_settings()
            print(f"Device name:      {settings['GATEWAY_NAME']}")
            print(f"Discovery prefix: {settings['GATEWAY_HA_DISCOVERY_PREFIX']}")
            print(f"Update URL:       {settings['UPDATE_URL'] or '(off)'}")
            print(f"Backup:           {settings['GATEWAY_BACKUP_REMOTE'] or '(off)'}")
            print(f"OTBR REST hosts:  {settings['GATEWAY_FIREWALL_OTBR_REST_HOSTS'] or '(every host)'}")
            print(f"SSH keys (page):  {len(read_ssh_keys().splitlines())}")
            print(f"Admin password:   {'set' if admin_is_set() else 'not set'}")
        elif args.command == "set-mqtt":
            password = _read_password("MQTT password: ") if args.username else ""
            save_mqtt(check_mqtt(args.host, args.port, args.username, password))
            if not args.no_restart:
                restart_mqtt_services()
        elif args.command == "admin-password":
            save_admin_password(_read_password("Admin password: "))
        elif args.command == "reset-admin":
            if admin_is_set():
                os.unlink(ADMIN_FILE)
    except (ConfigError, OSError, subprocess.CalledProcessError) as exc:
        print(f"gateway-config: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
