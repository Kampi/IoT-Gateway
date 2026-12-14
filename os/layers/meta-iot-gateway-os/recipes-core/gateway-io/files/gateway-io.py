#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

"""GPIO header and CAN bus to MQTT / Home Assistant.

GPIO: every configured line of the GPIO header (gpio-num0..7) becomes a
switch (output) or binary sensor (input) in Home Assistant via MQTT
discovery.

CAN: frames received on the SocketCAN interfaces are published to MQTT, raw
(per CAN ID) and, with a DBC file, decoded into signals. Each decoded signal
becomes a sensor in Home Assistant once its message is seen for the first
time. Sending (raw or DBC encoded) is off unless CAN_TX_ENABLE=1.

Configuration: /etc/default/gateway-io (see the comments there). MQTT
settings left empty fall back to /etc/default/gateway-telemetry.
"""

import json
import logging
import os
import re
import select
import signal
import subprocess
import sys
import threading
import time
from datetime import timedelta

import paho.mqtt.client as mqtt

log = logging.getLogger("gateway-io")

DEVICE_MANUFACTURER = "Daniel Kampert"
DEVICE_MODEL = "IoT Gateway I/O (GPIO header, CAN)"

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
    def __init__(self, lines, debounce_ms):
        import gpiod
        from gpiod.line import Direction, Edge, Value

        self.gpiod = gpiod
        self.Value = Value
        self.lines = []
        self.by_fd = {}
        for line in lines:
            path, offset = find_line(gpiod, line.name)
            if line.mode == "switch":
                settings = gpiod.LineSettings(
                    direction=Direction.OUTPUT,
                    active_low=line.inverted,
                    output_value=Value.ACTIVE if line.initial_on else Value.INACTIVE,
                )
            else:
                settings = gpiod.LineSettings(
                    direction=Direction.INPUT,
                    active_low=line.inverted,
                    edge_detection=Edge.BOTH,
                    debounce_period=timedelta(milliseconds=debounce_ms),
                )
            line.request = gpiod.request_lines(path, consumer="gateway-io", config={offset: settings})
            line.offset = offset
            line.state = line.request.get_value(offset) == Value.ACTIVE
            if line.mode == "binary_sensor":
                self.by_fd[line.request.fd] = line
            self.lines.append(line)
            log.info("GPIO %s (%s line %d): %s%s, %s", line.name, path, offset, line.mode,
                     " inverted" if line.inverted else "", "on" if line.state else "off")

    def set(self, line, on):
        line.request.set_value(line.offset, self.Value.ACTIVE if on else self.Value.INACTIVE)
        line.state = on

    def watch(self, on_change, stop):
        """Call on_change(line) for every edge of an input line."""
        if not self.by_fd:
            return
        while not stop.is_set():
            ready, _, _ = select.select(list(self.by_fd), [], [], 1.0)
            for fd in ready:
                line = self.by_fd[fd]
                line.request.read_edge_events()
                # Read the level instead of trusting the last event: several
                # edges can be queued, the current level is what counts.
                state = line.request.get_value(line.offset) == self.Value.ACTIVE
                if state != line.state:
                    line.state = state
                    on_change(line)


# ---- CAN -------------------------------------------------------------------


def parse_can_filter(text):
    """'123 7E0-7EF 18FEF100' -> list of (low, high), empty = everything."""
    ranges = []
    for entry in text.split():
        low, _, high = entry.partition("-")
        ranges.append((int(low, 16), int(high or low, 16)))
    return ranges


def parse_cansend(text):
    """cansend syntax: 123#DEADBEEF, 12345678#00 (extended), 123#R (remote)."""
    can_id, sep, data = text.strip().partition("#")
    if not sep or not re.fullmatch(r"[0-9A-Fa-f]{1,8}", can_id):
        raise ValueError(f"'{text}': expected <id>#<data>, e.g. 123#DEADBEEF")
    extended = len(can_id) > 3
    remote = data.upper().startswith("R")
    payload = b"" if remote else bytes.fromhex(data.replace(".", ""))
    if len(payload) > 8:
        raise ValueError(f"'{text}': more than 8 data bytes")
    return int(can_id, 16), extended, remote, payload


def can_link_state(iface):
    """('ERROR-ACTIVE' / 'ERROR-PASSIVE' / 'BUS-OFF' / 'STOPPED' / 'DOWN', rx errors, tx errors)"""
    try:
        out = subprocess.run(["ip", "-j", "-details", "link", "show", iface],
                             capture_output=True, text=True, timeout=5).stdout
        link = json.loads(out)[0]
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return "MISSING", None, None
    if "UP" not in link.get("flags", []):
        return "DOWN", None, None
    data = link.get("linkinfo", {}).get("info_data", {})
    berr = data.get("berr_counter", {})
    return data.get("state", "UNKNOWN"), berr.get("rx"), berr.get("tx")


class RateLimiter:
    """Latest value per key, published on change at most every interval.
    A change inside the interval is kept and flushed once it has passed."""

    def __init__(self, interval_s, changes_only=True):
        self.interval = interval_s
        self.changes_only = changes_only
        self.last_sent = {}
        self.last_value = {}
        self.pending = {}
        self.lock = threading.Lock()

    def offer(self, key, value, payload):
        now = time.monotonic()
        with self.lock:
            if self.changes_only and key in self.last_value and self.last_value[key] == value:
                # Back to the published value: a pending change is obsolete
                self.pending.pop(key, None)
                return None
            if now - self.last_sent.get(key, -1e9) >= self.interval:
                self.last_sent[key] = now
                self.last_value[key] = value
                self.pending.pop(key, None)
                return payload
            self.pending[key] = (value, payload)
            return None

    def due(self):
        now = time.monotonic()
        out = []
        with self.lock:
            for key, (value, payload) in list(self.pending.items()):
                if now - self.last_sent.get(key, -1e9) >= self.interval:
                    self.last_sent[key] = now
                    self.last_value[key] = value
                    del self.pending[key]
                    out.append((key, payload))
        return out


class CanInterface:
    def __init__(self, bridge, iface):
        self.bridge = bridge
        self.iface = iface
        self.key = slug(iface)
        self.bus = None
        self.rx_count = 0
        self.rx_rate = 0.0
        self.rate_since = time.monotonic()
        self.raw = RateLimiter(bridge.cfg["can_raw_interval"], bridge.cfg["can_raw_mode"] != "all")
        self.decoded = RateLimiter(bridge.cfg["can_decode_interval"])
        self.signals = {}  # message name -> last decoded signals (multiplexed messages fill up)
        self.discovered = set()
        self.topic = f"{bridge.base_topic}/can/{iface}"

    def open(self):
        import can
        self.bus = can.Bus(interface="socketcan", channel=self.iface, receive_own_messages=False)
        log.info("CAN %s opened", self.iface)

    def close(self):
        if self.bus is not None:
            try:
                self.bus.shutdown()
            except Exception:  # noqa: BLE001 - socket already gone
                pass
            self.bus = None

    def run(self, stop):
        while not stop.is_set():
            if self.bus is None:
                try:
                    self.open()
                except OSError as exc:
                    log.warning("CAN %s not available: %s, retrying", self.iface, exc)
                    stop.wait(5)
                    continue
            try:
                msg = self.bus.recv(timeout=0.2)
            except Exception as exc:  # noqa: BLE001 - can.CanError, OSError on link down
                log.warning("CAN %s receive failed: %s, reopening", self.iface, exc)
                self.close()
                stop.wait(2)
                continue
            if msg is not None and not msg.is_error_frame:
                self.rx_count += 1
                self.handle(msg)
            self.flush()

    def wanted(self, can_id):
        ranges = self.bridge.cfg["can_filter"]
        return not ranges or any(low <= can_id <= high for low, high in ranges)

    def handle(self, msg):
        if not self.wanted(msg.arbitration_id):
            return
        id_hex = f"{msg.arbitration_id:08X}" if msg.is_extended_id else f"{msg.arbitration_id:03X}"
        data = bytes(msg.data)
        if self.bridge.cfg["can_raw_mode"] != "off":
            payload = {"id": id_hex, "extended": msg.is_extended_id, "remote": msg.is_remote_frame,
                       "dlc": msg.dlc, "data": data.hex().upper(), "timestamp": round(msg.timestamp, 3)}
            ready = self.raw.offer(id_hex, data, payload)
            if ready:
                self.bridge.publish(f"{self.topic}/rx/{id_hex}", json.dumps(ready))
        db = self.bridge.dbc
        if db is None:
            return
        try:
            message = db.get_message_by_frame_id(msg.arbitration_id)
        except KeyError:
            return
        try:
            values = message.decode(data, decode_choices=True, allow_truncated=True)
        except Exception as exc:  # noqa: BLE001 - cantools raises various decode errors
            log.debug("CAN %s: cannot decode %s: %s", self.iface, message.name, exc)
            return
        values = {k: (str(v) if not isinstance(v, (int, float)) else v) for k, v in values.items()}
        merged = {**self.signals.get(message.name, {}), **values}
        self.signals[message.name] = merged
        if message.name not in self.discovered:
            self.discovered.add(message.name)
            self.bridge.publish_can_message_discovery(self, message)
        ready = self.decoded.offer(message.name, tuple(sorted(merged.items())), merged)
        if ready:
            self.bridge.publish(f"{self.topic}/{message.name}", json.dumps(ready))

    def flush(self):
        for id_hex, payload in self.raw.due():
            self.bridge.publish(f"{self.topic}/rx/{id_hex}", json.dumps(payload))
        for name, payload in self.decoded.due():
            self.bridge.publish(f"{self.topic}/{name}", json.dumps(payload))

    def update_rate(self):
        now = time.monotonic()
        self.rx_rate = self.rx_count / max(now - self.rate_since, 1e-3)
        self.rx_count = 0
        self.rate_since = now

    def send(self, can_id, extended, remote, data):
        import can
        if self.bus is None:
            raise OSError(f"{self.iface} is not open")
        self.bus.send(can.Message(arbitration_id=can_id, is_extended_id=extended,
                                  is_remote_frame=remote, data=data))


# ---- MQTT / Home Assistant -------------------------------------------------


class GatewayIO:
    def __init__(self, cfg):
        self.cfg = cfg
        self.device_id = read_machine_id()
        self.base_topic = f"gateway/{self.device_id}/io"
        self.availability_topic = f"{self.base_topic}/availability"
        self.prefix = cfg["discovery_prefix"]
        self.stop = threading.Event()

        self.gpio = GpioBridge(parse_gpio_config(cfg["gpio_config"]), cfg["gpio_debounce_ms"]) \
            if cfg["gpio_config"].split() else None
        self.gpio_lines = {line.key: line for line in self.gpio.lines} if self.gpio else {}

        self.dbc = None
        if cfg["can_dbc_file"] and os.path.exists(cfg["can_dbc_file"]):
            import cantools
            self.dbc = cantools.database.load_file(cfg["can_dbc_file"], strict=False)
            log.info("DBC %s: %d messages", cfg["can_dbc_file"], len(self.dbc.messages))
        elif cfg["can_dbc_file"]:
            log.info("No DBC file at %s, raw frames only", cfg["can_dbc_file"])
        self.can = {iface: CanInterface(self, iface) for iface in cfg["can_interfaces"]}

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

    # -- CAN

    def publish_can_discovery(self):
        device = self.device_info()
        for can_if in self.can.values():
            entities = {
                "state": {"name": f"{can_if.iface.upper()} State", "icon": "mdi:car-connected"},
                "rx_rate": {"name": f"{can_if.iface.upper()} RX Rate", "unit_of_measurement": "frames/s",
                            "state_class": "measurement", "icon": "mdi:swap-horizontal"},
                "rx_errors": {"name": f"{can_if.iface.upper()} RX Error Counter", "state_class": "measurement"},
                "tx_errors": {"name": f"{can_if.iface.upper()} TX Error Counter", "state_class": "measurement"},
            }
            for key, extra in entities.items():
                payload = {
                    "unique_id": f"{self.device_id}_io_{can_if.key}_{key}",
                    "state_topic": f"{can_if.topic}/status",
                    "value_template": f"{{{{ value_json.{key} }}}}",
                    "availability_topic": self.availability_topic,
                    "entity_category": "diagnostic",
                    "device": device,
                    **extra,
                }
                self.publish(self.discovery_topic("sensor", f"{can_if.key}_{key}"), json.dumps(payload),
                             retain=True, qos=1)
            for name in can_if.discovered:
                self.publish_can_message_discovery(can_if, self.dbc.get_message_by_name(name))

    def publish_can_message_discovery(self, can_if, message):
        device = self.device_info()
        for sig in message.signals:
            key = f"{can_if.key}_{slug(message.name)}_{slug(sig.name)}"
            payload = {
                "name": f"{message.name} {sig.name}",
                "unique_id": f"{self.device_id}_io_{key}",
                "state_topic": f"{can_if.topic}/{message.name}",
                "value_template": f"{{{{ value_json['{sig.name}'] }}}}",
                "availability_topic": self.availability_topic,
                "device": device,
            }
            if sig.unit:
                payload["unit_of_measurement"] = sig.unit
            if not sig.choices:
                payload["state_class"] = "measurement"
            self.publish(self.discovery_topic("sensor", key), json.dumps(payload), retain=True, qos=1)

    def publish_can_status(self):
        for can_if in self.can.values():
            can_if.update_rate()
            state, rx_err, tx_err = can_link_state(can_if.iface)
            self.publish(f"{can_if.topic}/status", json.dumps({
                "state": state, "rx_rate": round(can_if.rx_rate, 1), "rx_errors": rx_err, "tx_errors": tx_err,
            }), retain=True, qos=1)

    def handle_can_tx(self, can_if, subtopic, payload):
        if subtopic == "":
            can_id, extended, remote, data = parse_cansend(payload)
        else:
            if self.dbc is None:
                raise ValueError("DBC encoding needs CAN_DBC_FILE")
            message = self.dbc.get_message_by_name(subtopic)
            data = message.encode(json.loads(payload), strict=False)
            can_id, extended, remote = message.frame_id, message.is_extended_frame, False
        can_if.send(can_id, extended, remote, data)
        log.info("CAN %s TX %X#%s", can_if.iface, can_id, "R" if remote else bytes(data).hex().upper())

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
        if self.can:
            if self.cfg["can_tx_enable"]:
                client.subscribe(f"{self.base_topic}/can/+/tx", qos=1)
                client.subscribe(f"{self.base_topic}/can/+/tx/+", qos=1)
            self.publish_can_discovery()

    def on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        log.warning("Disconnected from MQTT broker: %s", reason_code)

    def on_message(self, client, userdata, msg):
        parts = msg.topic[len(self.base_topic) + 1:].split("/")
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
            elif len(parts) in (3, 4) and parts[0] == "can" and parts[2] == "tx":
                can_if = self.can.get(parts[1])
                if can_if is None:
                    log.warning("Ignoring TX for unknown CAN interface '%s'", parts[1])
                    return
                self.handle_can_tx(can_if, parts[3] if len(parts) == 4 else "", payload)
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

        threads = []
        if self.gpio:
            threads.append(threading.Thread(target=self.gpio.watch, args=(self.publish_gpio_state, self.stop),
                                            daemon=True))
        for can_if in self.can.values():
            threads.append(threading.Thread(target=can_if.run, args=(self.stop,), daemon=True))
        for t in threads:
            t.start()

        while not self.stop.wait(self.cfg["state_interval"]):
            # Periodic resync: retained states stay right even if an update was lost
            for line in self.gpio_lines.values():
                self.publish_gpio_state(line)
            if self.can:
                self.publish_can_status()

        log.info("Stopping")
        self.client.publish(self.availability_topic, "offline", qos=1, retain=True)
        for can_if in self.can.values():
            can_if.close()
        self.client.disconnect()
        self.client.loop_stop()


def load_config():
    raw_mode = env("CAN_RAW_MODE", "changes")
    if raw_mode not in ("off", "changes", "all"):
        raise ValueError("CAN_RAW_MODE must be off, changes or all")
    return {
        "mqtt_host": env("IO_MQTT_HOST") or env("MQTT_HOST", "localhost"),
        "mqtt_port": env_int("IO_MQTT_PORT", 0) or env_int("MQTT_PORT", 1883),
        "mqtt_username": env("IO_MQTT_USERNAME") or env("MQTT_USERNAME"),
        "mqtt_password": env("IO_MQTT_PASSWORD") or env("MQTT_PASSWORD"),
        "discovery_prefix": env("HA_DISCOVERY_PREFIX", "homeassistant"),
        "device_name": env("IO_DEVICE_NAME", "IoT-Gateway (I/O)"),
        "state_interval": env_int("IO_STATE_INTERVAL", 30),
        "gpio_config": env("IO_GPIO_CONFIG"),
        "gpio_debounce_ms": env_int("IO_GPIO_DEBOUNCE_MS", 20),
        "can_interfaces": env("CAN_INTERFACES").split(),
        "can_raw_mode": raw_mode,
        "can_raw_interval": env_int("CAN_RAW_MIN_INTERVAL_MS", 1000) / 1000,
        "can_decode_interval": env_int("CAN_DECODE_MIN_INTERVAL_MS", 1000) / 1000,
        "can_filter": parse_can_filter(env("CAN_FILTER")),
        "can_dbc_file": env("CAN_DBC_FILE"),
        "can_tx_enable": env("CAN_TX_ENABLE", "0") == "1",
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    try:
        config = load_config()
        bridge = GatewayIO(config)
    except (ValueError, LookupError, OSError) as exc:
        log.error("Configuration error: %s", exc)
        sys.exit(1)
    if not bridge.gpio_lines and not bridge.can:
        log.info("Neither IO_GPIO_CONFIG nor CAN_INTERFACES set, nothing to do")
        sys.exit(0)
    bridge.run()
