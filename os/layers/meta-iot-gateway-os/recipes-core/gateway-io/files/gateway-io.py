#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

"""GPIO header to MQTT / Home Assistant.

Every configured line of the GPIO header (gpio-num0..7) becomes a switch
(output) or binary sensor (input) in Home Assistant via MQTT discovery.

Rev 2.0.0: the header is driven by the PCF8574A expander IC1404 (I2C 0x38)
whose INT output is not connected. Without an interrupt the kernel offers no
edge events for its lines, so inputs are polled (IO_GPIO_POLL_MS) and
debounced in software. Lines of a GPIO controller with interrupts use edge
events as before.

Configuration: /etc/default/gateway-io (see the comments there). MQTT
settings left empty fall back to /etc/default/gateway-telemetry.
"""

import json
import logging
import os
import re
import select
import signal
import sys
import threading
from datetime import timedelta

import paho.mqtt.client as mqtt

log = logging.getLogger("gateway-io")

DEVICE_MANUFACTURER = "Daniel Kampert"
DEVICE_MODEL = "IoT Gateway I/O (GPIO header)"

GPIO_MODES = ("switch", "binary_sensor")
GPIO_OPTIONS = ("inverted", "on")


def env(name, default=""):
    return os.environ.get(name, default).strip()


def env_int(name, default):
    value = env(name)
    return int(value) if value else default


def read_machine_id():
    with open("/etc/machine-id") as f:
        return f.read().strip()


def slug(text):
    return re.sub(r"[^a-z0-9_]+", "_", text.lower()).strip("_")


# ---- GPIO ------------------------------------------------------------------


class GpioLine:
    def __init__(self, name, mode, inverted=False, initial_on=False):
        self.name = name
        self.mode = mode
        self.inverted = inverted
        self.initial_on = initial_on
        self.key = slug(name)
        match = re.fullmatch(r"gpio-num(\d+)", name)
        self.label = f"GPIO {match.group(1)}" if match else name
        self.request = None
        self.offset = None
        self.state = None
        self.polled = False
        self.candidate = None


def parse_gpio_config(text):
    """'gpio-num0=switch gpio-num1=binary_sensor,inverted gpio-num2=switch,on'"""
    lines = []
    for entry in text.split():
        name, _, spec = entry.partition("=")
        mode, *options = spec.split(",")
        if mode in ("", "off", "none"):
            continue
        if mode not in GPIO_MODES:
            raise ValueError(f"{entry}: mode must be one of {', '.join(GPIO_MODES)} or off")
        unknown = set(options) - set(GPIO_OPTIONS)
        if unknown:
            raise ValueError(f"{entry}: unknown option(s) {', '.join(sorted(unknown))}")
        lines.append(GpioLine(name, mode, "inverted" in options, "on" in options))
    return lines


def find_line(gpiod, name):
    """(chip path, offset) of the line with this gpio-line-names label."""
    for entry in sorted(os.listdir("/dev")):
        if not entry.startswith("gpiochip"):
            continue
        path = f"/dev/{entry}"
        try:
            with gpiod.Chip(path) as chip:
                return path, chip.line_offset_from_id(name)
        except (OSError, ValueError):
            continue
    raise LookupError(f"GPIO line '{name}' not found")


class GpioBridge:
    def __init__(self, lines, debounce_ms, poll_ms):
        import gpiod
        from gpiod.line import Direction, Edge, Value

        self.gpiod = gpiod
        self.Value = Value
        self.poll_s = max(poll_ms, 10) / 1000
        self.lines = []
        self.by_fd = {}
        self.polled = []
        for line in lines:
            path, offset = find_line(gpiod, line.name)
            if line.mode == "switch":
                settings = gpiod.LineSettings(
                    direction=Direction.OUTPUT,
                    active_low=line.inverted,
                    output_value=Value.ACTIVE if line.initial_on else Value.INACTIVE,
                )
                line.request = gpiod.request_lines(path, consumer="gateway-io", config={offset: settings})
            else:
                try:
                    settings = gpiod.LineSettings(
                        direction=Direction.INPUT,
                        active_low=line.inverted,
                        edge_detection=Edge.BOTH,
                        debounce_period=timedelta(milliseconds=debounce_ms),
                    )
                    line.request = gpiod.request_lines(path, consumer="gateway-io", config={offset: settings})
                except OSError:
                    # No interrupt for this line (PCF8574A without INT): poll it
                    settings = gpiod.LineSettings(direction=Direction.INPUT, active_low=line.inverted)
                    line.request = gpiod.request_lines(path, consumer="gateway-io", config={offset: settings})
                    line.polled = True
            line.offset = offset
            line.state = line.request.get_value(offset) == Value.ACTIVE
            if line.mode == "binary_sensor":
                if line.polled:
                    self.polled.append(line)
                else:
                    self.by_fd[line.request.fd] = line
            self.lines.append(line)
            log.info(
                "GPIO %s (%s line %d): %s%s%s, %s",
                line.name,
                path,
                offset,
                line.mode,
                " inverted" if line.inverted else "",
                " polled" if line.polled else "",
                "on" if line.state else "off",
            )

    def set(self, line, on):
        line.request.set_value(line.offset, self.Value.ACTIVE if on else self.Value.INACTIVE)
        line.state = on

    def read(self, line):
        return line.request.get_value(line.offset) == self.Value.ACTIVE

    def watch(self, on_change, stop):
        """Call on_change(line) for every change of an input line: edge events
        where the controller has an interrupt, polling otherwise."""
        if not self.by_fd and not self.polled:
            return
        while not stop.is_set():
            if self.by_fd:
                timeout = self.poll_s if self.polled else 1.0
                ready, _, _ = select.select(list(self.by_fd), [], [], timeout)
            else:
                ready = []
                stop.wait(self.poll_s)
            for fd in ready:
                line = self.by_fd[fd]
                line.request.read_edge_events()
                # Read the level instead of trusting the last event: several
                # edges can be queued, the current level is what counts.
                state = self.read(line)
                if state != line.state:
                    line.state = state
                    on_change(line)
            for line in self.polled:
                try:
                    state = self.read(line)
                except OSError as exc:  # I2C error, try again next round
                    log.debug("GPIO %s: read failed: %s", line.name, exc)
                    continue
                # Software debounce: a new level must be read twice in a row
                if state == line.state:
                    line.candidate = None
                elif line.candidate == state:
                    line.candidate = None
                    line.state = state
                    on_change(line)
                else:
                    line.candidate = state


# ---- MQTT / Home Assistant -------------------------------------------------


class GatewayIO:
    def __init__(self, cfg):
        self.cfg = cfg
        self.device_id = read_machine_id()
        self.base_topic = f"gateway/{self.device_id}/io"
        self.availability_topic = f"{self.base_topic}/availability"
        self.prefix = cfg["discovery_prefix"]
        self.stop = threading.Event()

        self.gpio = (
            GpioBridge(parse_gpio_config(cfg["gpio_config"]), cfg["gpio_debounce_ms"], cfg["gpio_poll_ms"])
            if cfg["gpio_config"].split()
            else None
        )
        self.gpio_lines = {line.key: line for line in self.gpio.lines} if self.gpio else {}

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"gateway-io-{self.device_id}")
        if cfg["mqtt_username"]:
            self.client.username_pw_set(cfg["mqtt_username"], cfg["mqtt_password"] or None)
        self.client.will_set(self.availability_topic, "offline", qos=1, retain=True)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message

    def publish(self, topic, payload, retain=False, qos=0):
        self.client.publish(topic, payload, qos=qos, retain=retain)

    def device_info(self):
        return {
            "identifiers": [f"{self.device_id}_io"],
            "name": self.cfg["device_name"],
            "manufacturer": DEVICE_MANUFACTURER,
            "model": DEVICE_MODEL,
            "via_device": self.device_id,
        }

    def discovery_topic(self, component, key):
        return f"{self.prefix}/{component}/{self.device_id}_io/{key}/config"

    # -- GPIO

    def gpio_topic(self, line):
        return f"{self.base_topic}/gpio/{line.key}"

    def publish_gpio_state(self, line):
        self.publish(f"{self.gpio_topic(line)}/state", "ON" if line.state else "OFF", retain=True, qos=1)

    def publish_gpio_discovery(self):
        device = self.device_info()
        for line in self.gpio_lines.values():
            payload = {
                "name": line.label,
                "unique_id": f"{self.device_id}_io_{line.key}",
                "state_topic": f"{self.gpio_topic(line)}/state",
                "availability_topic": self.availability_topic,
                "device": device,
            }
            if line.mode == "switch":
                payload["command_topic"] = f"{self.gpio_topic(line)}/set"
                payload["icon"] = "mdi:electric-switch"
            else:
                payload["icon"] = "mdi:import"
            # A line that changed its mode leaves the old entity behind
            for component in GPIO_MODES:
                topic = self.discovery_topic(component, line.key)
                self.publish(topic, json.dumps(payload) if component == line.mode else "", retain=True, qos=1)

    # -- MQTT callbacks

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code != 0:
            log.error("Failed to connect to MQTT broker: %s", reason_code)
            return
        log.info("Connected to MQTT broker at %s:%d", self.cfg["mqtt_host"], self.cfg["mqtt_port"])
        client.publish(self.availability_topic, "online", qos=1, retain=True)
        if self.gpio_lines:
            client.subscribe(f"{self.base_topic}/gpio/+/set", qos=1)
            self.publish_gpio_discovery()
            for line in self.gpio_lines.values():
                self.publish_gpio_state(line)

    def on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        log.warning("Disconnected from MQTT broker: %s", reason_code)

    def on_message(self, client, userdata, msg):
        parts = msg.topic[len(self.base_topic) + 1 :].split("/")
        payload = msg.payload.decode(errors="replace").strip()
        try:
            if len(parts) == 3 and parts[0] == "gpio" and parts[2] == "set":
                line = self.gpio_lines.get(parts[1])
                if line is None or line.mode != "switch":
                    log.warning("Ignoring command for GPIO '%s' (not a switch)", parts[1])
                    return
                if payload not in ("ON", "OFF"):
                    log.warning("GPIO %s: expected ON or OFF, got '%s'", line.name, payload)
                    return
                self.gpio.set(line, payload == "ON")
                log.info("GPIO %s set %s", line.name, payload)
                self.publish_gpio_state(line)
        except Exception as exc:  # noqa: BLE001 - one bad command must not stop the bridge
            log.error("Command on %s failed: %s", msg.topic, exc)

    # -- main loop

    def run(self):
        def shutdown(signum, frame):
            self.stop.set()

        signal.signal(signal.SIGTERM, shutdown)
        signal.signal(signal.SIGINT, shutdown)

        self.client.connect_async(self.cfg["mqtt_host"], self.cfg["mqtt_port"], keepalive=60)
        self.client.loop_start()

        if self.gpio:
            threading.Thread(target=self.gpio.watch, args=(self.publish_gpio_state, self.stop), daemon=True).start()

        while not self.stop.wait(self.cfg["state_interval"]):
            # Periodic resync: retained states stay right even if an update was lost
            for line in self.gpio_lines.values():
                self.publish_gpio_state(line)

        log.info("Stopping")
        self.client.publish(self.availability_topic, "offline", qos=1, retain=True)
        self.client.disconnect()
        self.client.loop_stop()


def mqtt_login():
    """Login of the broker: IO_MQTT_*, else MQTT_* of gateway-telemetry, else
    the common login of /etc/default/gateway-mqtt (README "MQTT")."""
    for prefix in ("IO_MQTT", "MQTT", "GATEWAY_MQTT"):
        if env(f"{prefix}_USERNAME"):
            return env(f"{prefix}_USERNAME"), env(f"{prefix}_PASSWORD")
    return "", ""


def load_config():
    username, password = mqtt_login()
    # Broker: IO_MQTT_*, else the common one of /etc/default/gateway-mqtt, else
    # MQTT_* of gateway-telemetry
    broker = "GATEWAY_MQTT" if env("GATEWAY_MQTT_HOST") else "MQTT"
    return {
        "mqtt_host": env("IO_MQTT_HOST") or env(f"{broker}_HOST", "localhost"),
        "mqtt_port": env_int("IO_MQTT_PORT", 0) or env_int(f"{broker}_PORT", 1883),
        "mqtt_username": username,
        "mqtt_password": password,
        "discovery_prefix": env("GATEWAY_HA_DISCOVERY_PREFIX") or env("HA_DISCOVERY_PREFIX", "homeassistant"),
        "device_name": env("IO_DEVICE_NAME", "IoT-Gateway (I/O)"),
        "state_interval": env_int("IO_STATE_INTERVAL", 30),
        "gpio_config": env("IO_GPIO_CONFIG"),
        "gpio_debounce_ms": env_int("IO_GPIO_DEBOUNCE_MS", 20),
        "gpio_poll_ms": env_int("IO_GPIO_POLL_MS", 100),
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    try:
        config = load_config()
        bridge = GatewayIO(config)
    except (ValueError, LookupError, OSError) as exc:
        log.error("Configuration error: %s", exc)
        sys.exit(1)
    if not bridge.gpio_lines:
        log.info("IO_GPIO_CONFIG is empty, nothing to do")
        sys.exit(0)
    bridge.run()
