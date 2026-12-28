#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

"""Mains / battery supervision of the IoT-Gateway mainboard (rev 2.0.0).

The TPS2121 power mux switches between mains (IN1) and the battery (IN2).
Its ST output reaches GPIO7 of the CM4 (gpio-line-names "powermux-status"):
POWER_BATTERY_LEVEL is the level on battery.

The battery only bridges short mains dropouts and gives the gateway time for
a clean shutdown, it does not run the gateway:

- on a switch to battery the external USB-A port X1701 (up to 0.5 A, more than
  the boost converter has to spare) is switched off first, port power of the
  USB hub
- then all radio modules (LoRa, ESP32-C3, Zigbee, Thread,
  wM-Bus) are held in reset at once: their services are stopped and
  "module-reset hold all" drives the reset lines low (gateway-module-reset)
- if mains returns within POWER_SHUTDOWN_DELAY seconds (ride-through), the
  modules are released, their services started again and the USB-A port is
  switched on
- otherwise the offline status of the gateway is published (retained
  "offline" on POWER_OFFLINE_TOPICS: a clean MQTT disconnect of a dying
  gateway does not trigger the broker's last will) and the gateway powers off
- independent of the delay: power off when the battery (MAX17048) drops to
  POWER_SHUTDOWN_PERCENT

Also writes the power source to /run/gateway-power/state ("mains" /
"battery", read by gateway-telemetry, Home Assistant binary sensor "Mains
Power") and sends Home Assistant events ("Power Event" entity).

Works without MQTT: the events are best effort, the shutdown does not depend
on the broker.
"""

import glob
import json
import logging
import os
import shlex
import subprocess
import sys
import time

log = logging.getLogger("gateway-power-monitor")

STATE_DIR = "/run/gateway-power"
STATE_FILE = os.path.join(STATE_DIR, "state")
TELEMETRY_CONF = "/etc/default/gateway-telemetry"
# Options file of mosquitto_pub with the broker login (XDG_CONFIG_HOME), so
# the password is not on the command line (process list)
MQTT_LOGIN_DIR = os.path.join(STATE_DIR, "mqtt")


def env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


LINE = os.environ.get("POWER_GPIO_LINE", "powermux-status")
BATTERY_LEVEL = env_int("POWER_BATTERY_LEVEL", 1)
SHUTDOWN_PERCENT = env_int("POWER_SHUTDOWN_PERCENT", 10)
SHUTDOWN_DELAY = env_int("POWER_SHUTDOWN_DELAY", 5)
INTERVAL = env_int("POWER_POLL_INTERVAL", 1)
# A source change must be seen this many times in a row (debounce)
DEBOUNCE = 2
# Services of the radio modules, stopped on battery (systemd units)
MODULE_SERVICES = os.environ.get("POWER_MODULE_SERVICES", "").split()
# Retained "offline" before the power off, {id} = /etc/machine-id
OFFLINE_TOPICS = os.environ.get(
    "POWER_OFFLINE_TOPICS", "gateway/{id}/telemetry/availability gateway/{id}/io/availability"
).split()
MODULE_RESET = "/usr/libexec/gateway-os/module-reset"
# Pulse after the boot that switches on the battery protection BQ29704 after
# a cell was connected (issue #12), empty = none
WAKE_LINE = os.environ.get("POWER_WAKE_LINE", "battery-wake")
# "disable" attribute of the hub port of the USB-A port, empty = not switched
USB_PORT = os.environ.get("POWER_USB_PORT", "")


def read_source():
    out = subprocess.run(["gpioget", "--numeric", LINE], capture_output=True, text=True, timeout=5)
    if out.returncode != 0:
        raise OSError(out.stderr.strip() or "gpioget failed")
    return "battery" if int(out.stdout.strip()) == BATTERY_LEVEL else "mains"


def read_battery_percent():
    for path in glob.glob("/sys/class/power_supply/*/capacity"):
        try:
            with open(path) as f:
                return int(f.read().strip())
        except (OSError, ValueError):
            continue
    return None


def write_state(source):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        f.write(source + "\n")
    os.replace(tmp, STATE_FILE)


def mqtt_settings():
    """Broker settings of gateway-telemetry (shell style KEY="value" file).
    GATEWAY_MQTT_HOST and the login come from /etc/default/gateway-mqtt
    (environment of the unit), a non-empty MQTT_USERNAME in the file of gateway-telemetry overrides it."""
    conf = {
        "MQTT_USERNAME": os.environ.get("GATEWAY_MQTT_USERNAME", ""),
        "MQTT_PASSWORD": os.environ.get("GATEWAY_MQTT_PASSWORD", ""),
    }
    login = dict(conf)
    try:
        with open(TELEMETRY_CONF) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                conf[key.strip()] = " ".join(shlex.split(value)) if value.strip() else ""
    except OSError:
        pass
    if not conf.get("MQTT_USERNAME"):
        # Empty MQTT_USERNAME in the file of gateway-telemetry (older image)
        conf.update(login)
    if os.environ.get("GATEWAY_MQTT_HOST"):
        conf["MQTT_HOST"] = os.environ["GATEWAY_MQTT_HOST"]
        conf["MQTT_PORT"] = os.environ.get("GATEWAY_MQTT_PORT", "")
    return conf


def machine_id():
    with open("/etc/machine-id") as f:
        return f.read().strip()


def publish(topic, payload, retain=False):
    """mosquitto_pub with the broker of gateway-telemetry (best effort, short
    timeout: never blocks the shutdown)."""
    conf = mqtt_settings()
    host = conf.get("MQTT_HOST")
    if not host:
        return
    cmd = [
        "mosquitto_pub",
        "-h",
        host,
        "-p",
        conf.get("MQTT_PORT", "1883") or "1883",
        "-q",
        "1",
        "-t",
        topic,
        "-m",
        payload,
    ]
    if retain:
        cmd.append("-r")
    env = None
    if conf.get("MQTT_USERNAME"):
        try:
            write_mqtt_login(conf["MQTT_USERNAME"], conf.get("MQTT_PASSWORD", ""))
            env = dict(os.environ, XDG_CONFIG_HOME=MQTT_LOGIN_DIR)
        except OSError as exc:
            log.warning("Could not write the MQTT login for mosquitto_pub: %s", exc)
            return
    try:
        subprocess.run(cmd, timeout=3, capture_output=True, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("Could not publish to %s: %s", topic, exc)


def write_mqtt_login(user, password):
    """Options file of mosquitto_pub (one option per line, the value is the
    rest of the line), only readable by root."""
    os.makedirs(MQTT_LOGIN_DIR, mode=0o700, exist_ok=True)
    path = os.path.join(MQTT_LOGIN_DIR, "mosquitto_pub")
    content = f"-u {user}\n-P {password}\n"
    try:
        with open(path) as f:
            if f.read() == content:
                return
    except OSError:
        pass
    tmp = path + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(content)
    os.replace(tmp, path)


def send_event(event_type, **extra):
    """Home Assistant MQTT event."""
    publish(f"gateway/{machine_id()}/power/event", json.dumps({"event_type": event_type, **extra}))


def usb_port_power(on):
    """Switches VBUS of the external USB-A port (port power of the USB hub:
    PRTPWR2 of IC1701 enables the power switch IC1702)."""
    if not USB_PORT:
        return
    value = "0" if on else "1"
    try:
        with open(USB_PORT) as f:
            if f.read().strip() == value:
                return
        with open(USB_PORT, "w") as f:
            f.write(value)
        log.warning("USB-A port switched %s", "on" if on else "off")
    except OSError as exc:
        log.warning("Cannot switch the USB-A port (%s): %s", USB_PORT, exc)


class Modules:
    """Holds all radio modules in reset while the gateway runs on battery."""

    def __init__(self):
        self.hold = None
        self.stopped = []

    def stop(self):
        if self.hold is not None:
            return
        self.stopped = [
            unit
            for unit in MODULE_SERVICES
            if subprocess.run(["systemctl", "is-active", "--quiet", unit]).returncode == 0
        ]
        # --no-block: the reset below must not wait for slow services
        if self.stopped:
            subprocess.run(["systemctl", "stop", "--no-block", *self.stopped])
        # Also stops the boot-time instances (LoRa, ESP32-C3) and frees the
        # reset lines for the hold below
        subprocess.run(["systemctl", "stop", "module-reset@*.service"])
        try:
            self.hold = subprocess.Popen([MODULE_RESET, "hold", "all"])
        except OSError as exc:
            log.error("Cannot hold the modules in reset: %s", exc)
            self.hold = None
            return
        log.warning("Radio modules held in reset (stopped: %s)", " ".join(self.stopped) or "-")

    def start(self):
        if self.hold is None:
            return
        self.hold.terminate()
        try:
            self.hold.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.hold.kill()
        self.hold = None
        # Boot-time instances (multi-user.target.wants) and the module services
        boot = [
            os.path.basename(p) for p in glob.glob("/etc/systemd/system/multi-user.target.wants/module-reset@*.service")
        ]
        units = boot + self.stopped
        if units:
            subprocess.run(["systemctl", "start", "--no-block", *units])
        log.info("Radio modules released (started: %s)", " ".join(units) or "-")
        self.stopped = []


def shutdown(reason, percent):
    log.warning("Shutting down: %s", reason)
    send_event("shutdown", reason=reason, battery=percent)
    mid = machine_id()
    for topic in OFFLINE_TOPICS:
        publish(topic.replace("{id}", mid), "offline", retain=True)
    subprocess.run(["systemctl", "poweroff"])
    # systemd stops this service now
    time.sleep(60)


def battery_wake():
    """~100 ms high on Battery-Wake: pulls V- of the BQ29704 to BAT- so the
    protection FETs switch on after a cell was connected. Must not stay on
    (it raises the overcurrent threshold of the protection)."""
    if not WAKE_LINE:
        return
    try:
        pulse = subprocess.Popen(["gpioset", "--consumer", "battery-wake", f"{WAKE_LINE}=1"])
        time.sleep(0.1)
        pulse.terminate()
        pulse.wait(timeout=5)
        log.info("Battery wake pulse on %s", WAKE_LINE)
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("Battery wake pulse on %s failed: %s", WAKE_LINE, exc)


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    battery_wake()
    log.info(
        "Line %s, battery level %d, shutdown at %d %% or after %d s on battery",
        LINE,
        BATTERY_LEVEL,
        SHUTDOWN_PERCENT,
        SHUTDOWN_DELAY,
    )

    modules = Modules()
    source = None
    candidate, seen = None, 0
    on_battery_since = None

    while True:
        try:
            current = read_source()
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            log.error("Cannot read %s: %s", LINE, exc)
            time.sleep(INTERVAL)
            continue

        if current != source:
            seen = seen + 1 if current == candidate else 1
            candidate = current
            if source is None or seen >= DEBOUNCE:
                if source is not None:
                    log.warning("Power source: %s -> %s", source, current)
                    send_event(
                        "on_battery" if current == "battery" else "mains_restored", battery=read_battery_percent()
                    )
                else:
                    log.info("Power source: %s", current)
                source = current
                write_state(source)
                on_battery_since = time.monotonic() if source == "battery" else None
                if source == "battery":
                    usb_port_power(False)
                    modules.stop()
                else:
                    modules.start()
                    usb_port_power(True)
        else:
            candidate, seen = None, 0

        if source == "battery":
            percent = read_battery_percent()
            if percent is not None and percent <= SHUTDOWN_PERCENT:
                shutdown(f"battery at {percent} %", percent)
            elif SHUTDOWN_DELAY > 0 and time.monotonic() - on_battery_since >= SHUTDOWN_DELAY:
                shutdown(f"{SHUTDOWN_DELAY} s on battery", percent)

        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
