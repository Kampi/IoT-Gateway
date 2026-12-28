#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

"""ESP-NOW to MQTT bridge (ESP32-C3 on /dev/espnow, firmware/ESP32-C3).

Topics below ESPNOW_BASE_TOPIC, <mac> = 12 lower case hex digits:

  <mac>/rx                 received frame: {"payload": "<hex>", "text": "...",
                           "rssi", "channel", "dst", "broadcast"}
                           ("text" only if the payload is printable UTF-8)
  <mac>/tx                 send a frame: {"payload": "<hex>"} or {"text": "..."}
  <mac>/tx/result          {"status": "ok"} or {"status": "error", "error": "..."}
  bridge/state             online / offline (retained)
  bridge/info              firmware, MAC, channel, peers, ... (retained)
  bridge/channel/set       channel 1..13, until the next restart
  bridge/peer/add, remove  MAC address

Home Assistant (MQTT discovery, ESPNOW_HA_DISCOVERY): device "IoT-Gateway
(ESP-NOW)" (connection state, channel, dropped frames), connected via the
gateway device of gateway-telemetry, and one device per sender with RSSI,
last seen and a sensor for every number in a JSON payload, e.g.
{"temperature": 21.5, "humidity": 48} (not "id").

The ESP32-C3 keeps no settings: channel and peers are set again after every
restart of the ESP. Configuration: /etc/default/espnow2mqtt, empty MQTT
settings fall back to /etc/default/gateway-telemetry.
"""

import json
import logging
import os
import queue
import re
import signal
import struct
import sys
import time
from collections import OrderedDict, deque

import paho.mqtt.client as mqtt
import serial

log = logging.getLogger("espnow2mqtt")

# Protocol of the firmware (firmware/ESP32-C3/src/protocol.h)
PROTO_VERSION = 1
INFO = 0x01
RX = 0x02
RESULT = 0x03
GET_INFO = 0x81
SET_CHANNEL = 0x82
ADD_PEER = 0x83
DEL_PEER = 0x84
SEND = 0x85

MAX_DATA = 1470
MAX_FRAME = 2048
# ESP_NOW_MAX_TOTAL_PEER_NUM
MAX_PEERS = 20
BROADCAST = b"\xff" * 6

# JSON fields of a sender that get a sensor in Home Assistant: name ->
# (device class, unit). Other numbers get a plain sensor without a unit.
KNOWN_FIELDS = {
    "temperature": ("temperature", "°C"),
    "humidity": ("humidity", "%"),
    "pressure": ("pressure", "hPa"),
    "battery": ("battery", "%"),
    "voltage": ("voltage", "V"),
    "current": ("current", "A"),
    "power": ("power", "W"),
    "energy": ("energy", "kWh"),
    "illuminance": ("illuminance", "lx"),
    "co2": ("carbon_dioxide", "ppm"),
    "pm25": ("pm25", "µg/m³"),
}
# Counters of the frames, not a measurement
IGNORED_FIELDS = {"id", "seq"}

INFO_INTERVAL = 10
INFO_TIMEOUT = 35
COMMAND_TIMEOUT = 3

ESP_ERRORS = {
    -1: "not acknowledged",
    0x102: "invalid argument",
    0x104: "invalid size",
    0x106: "not supported",
    0x107: "timeout",
    0x3067: "out of memory",
    0x3068: "peer list full",
    0x3069: "peer not found",
}


# ---- Protocol ---------------------------------------------------------------


def crc16(data):
    """CRC-16/CCITT-FALSE"""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return crc


def cobs_encode(data):
    out = bytearray()
    block = bytearray()
    for byte in data:
        if byte:
            block.append(byte)
        if not byte or len(block) == 254:
            out.append(len(block) + 1)
            out += block
            block.clear()
    out.append(len(block) + 1)
    return bytes(out + block)


def cobs_decode(data):
    out = bytearray()
    pos = 0
    while pos < len(data):
        code = data[pos]
        if code == 0 or pos + code > len(data):
            raise ValueError("invalid COBS data")
        out += data[pos + 1 : pos + code]
        pos += code
        if code != 0xFF and pos < len(data):
            out.append(0)
    return bytes(out)


def encode_frame(frame_type, seq, body=b""):
    raw = bytes((frame_type, seq)) + body
    # The leading delimiter ends whatever the ESP received before
    return b"\0" + cobs_encode(raw + struct.pack("<H", crc16(raw))) + b"\0"


def decode_frame(data):
    """(type, seq, body) of a frame without its delimiters"""
    raw = cobs_decode(data)
    if len(raw) < 4 or crc16(raw[:-2]) != struct.unpack("<H", raw[-2:])[0]:
        raise ValueError("CRC error")
    return raw[0], raw[1], raw[2:-2]


# ---- Helpers ----------------------------------------------------------------


def env(name, default=""):
    return os.environ.get(name, default).strip()


def parse_mac(text):
    digits = re.sub(r"[:-]", "", text.strip())
    if not re.fullmatch(r"[0-9a-fA-F]{12}", digits):
        raise ValueError(f"'{text}' is not a MAC address")
    return bytes.fromhex(digits)


def parse_channel(text):
    channel = int(text)
    if not 1 <= channel <= 13:
        raise ValueError(f"channel {channel} is not in the range 1..13")
    return channel


def parse_tx(payload):
    """Data of a <mac>/tx message"""
    message = json.loads(payload)
    if not isinstance(message, dict) or ("payload" in message) == ("text" in message):
        raise ValueError('expected {"payload": "<hex>"} or {"text": "..."}')
    if "text" in message:
        data = str(message["text"]).encode()
    else:
        data = bytes.fromhex(str(message["payload"]))
    if not 1 <= len(data) <= MAX_DATA:
        raise ValueError(f"1 to {MAX_DATA} bytes allowed, got {len(data)}")
    return data


def numeric_fields(text):
    """Numbers of a JSON object payload: name -> value, empty for anything else."""
    if text is None:
        return {}
    try:
        message = json.loads(text)
    except ValueError:
        return {}
    if not isinstance(message, dict):
        return {}
    return {
        key: value
        for key, value in message.items()
        if isinstance(value, (int, float))
        and not isinstance(value, bool)
        and re.fullmatch(r"[A-Za-z0-9_]{1,32}", key)
        and key.lower() not in IGNORED_FIELDS
    }


def printable(data):
    try:
        text = data.decode()
    except UnicodeDecodeError:
        return None
    return text if text and all(c.isprintable() or c in "\r\n\t" for c in text) else None


# ---- Bridge -----------------------------------------------------------------


class Bridge:
    def __init__(self, cfg):
        self.cfg = cfg
        self.base = cfg["base_topic"]
        self.channel = cfg["channel"]
        # MAC -> fixed (from the configuration, never replaced by a new one)
        self.peers = OrderedDict((mac, True) for mac in [BROADCAST, *cfg["peers"]])
        self.running = True

        self.port = None
        self.buffer = bytearray()
        self.seq = 0
        self.commands = deque()  # (type, body, callback)
        self.pending = None  # (type, seq, callback, deadline)
        self.messages = queue.Queue()

        self.info = None
        self.last_info = None
        self.next_poll = 0
        self.started = time.monotonic()
        self.reported_missing = False

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cfg["client_id"])
        if cfg["mqtt_username"]:
            self.client.username_pw_set(cfg["mqtt_username"], cfg["mqtt_password"] or None)
        self.client.will_set(f"{self.base}/bridge/state", "offline", qos=1, retain=True)
        self.client.on_connect = self.on_connect
        # Home Assistant: MAC -> fields announced in this MQTT session
        self.announced = {}
        self.client.on_message = lambda client, userdata, msg: self.messages.put((msg.topic, msg.payload))

    # -- MQTT

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code != 0:
            log.error("Failed to connect to the MQTT broker: %s", reason_code)
            return
        log.info("Connected to the MQTT broker at %s:%d", self.cfg["mqtt_host"], self.cfg["mqtt_port"])
        for topic in ("+/tx", "bridge/channel/set", "bridge/peer/add", "bridge/peer/remove"):
            client.subscribe(f"{self.base}/{topic}", qos=1)
        # A new session (e.g. a restart of the broker) announces everything again
        self.announced.clear()
        self.publish_bridge_discovery()
        self.publish_state()

    # -- Home Assistant

    def discovery(self, component, object_id, config):
        topic = f"{self.cfg['discovery_prefix']}/{component}/{self.cfg['device_id']}_espnow/{object_id}/config"
        self.client.publish(topic, json.dumps(config), qos=1, retain=True)

    def bridge_device(self):
        device = {
            "identifiers": [f"{self.cfg['device_id']}_espnow"],
            "name": self.cfg["device_name"],
            "manufacturer": "Espressif",
            "model": "ESP32-C3 ESP-NOW bridge",
            "via_device": self.cfg["device_id"],
        }
        if self.info:
            device["sw_version"] = self.info["firmware"]
            device["connections"] = [["mac", ":".join(self.info["mac"][i : i + 2] for i in range(0, 12, 2))]]
        return device

    def publish_bridge_discovery(self):
        if not self.cfg["ha_discovery"]:
            return
        device = self.bridge_device()
        uid = f"{self.cfg['device_id']}_espnow"
        state = f"{self.base}/bridge/state"
        info = f"{self.base}/bridge/info"
        self.discovery(
            "binary_sensor",
            "state",
            {
                "name": "Connection state",
                "unique_id": f"{uid}_state",
                "state_topic": state,
                "payload_on": "online",
                "payload_off": "offline",
                "device_class": "connectivity",
                "entity_category": "diagnostic",
                "device": device,
            },
        )
        for key, name, extra in (
            ("channel", "Channel", {"icon": "mdi:wifi"}),
            ("dropped", "Dropped frames", {"state_class": "total_increasing", "icon": "mdi:alert-circle-outline"}),
        ):
            self.discovery(
                "sensor",
                key,
                {
                    "name": name,
                    "unique_id": f"{uid}_{key}",
                    "state_topic": info,
                    "value_template": f"{{{{ value_json.{key} }}}}",
                    "availability_topic": state,
                    "payload_available": "online",
                    "payload_not_available": "offline",
                    "entity_category": "diagnostic",
                    "device": device,
                    **extra,
                },
            )

    def publish_sender_discovery(self, mac, fields):
        """Device of a sender, announced at its first frame and again when its
        payload has new fields."""
        if not self.cfg["ha_discovery"]:
            return
        known = self.announced.get(mac)
        if known is not None and set(fields) <= known:
            return
        fields = set(fields) | (known or set())
        self.announced[mac] = fields
        uid = f"espnow_{mac}"
        device = {
            "identifiers": [uid],
            "name": f"ESP-NOW {mac}",
            "connections": [["mac", ":".join(mac[i : i + 2] for i in range(0, 12, 2))]],
            "via_device": f"{self.cfg['device_id']}_espnow",
        }
        common = {
            "state_topic": f"{self.base}/{mac}/rx",
            "availability_topic": f"{self.base}/bridge/state",
            "payload_available": "online",
            "payload_not_available": "offline",
            "device": device,
        }
        self.discovery(
            "sensor",
            f"{mac}_rssi",
            {
                "name": "RSSI",
                "unique_id": f"{uid}_rssi",
                "value_template": "{{ value_json.rssi }}",
                "device_class": "signal_strength",
                "unit_of_measurement": "dBm",
                "state_class": "measurement",
                "entity_category": "diagnostic",
                **common,
            },
        )
        self.discovery(
            "sensor",
            f"{mac}_last_seen",
            {
                "name": "Last seen",
                "unique_id": f"{uid}_last_seen",
                "value_template": "{{ now().isoformat() }}",
                "device_class": "timestamp",
                "entity_category": "diagnostic",
                **common,
            },
        )
        for key in sorted(fields):
            device_class, unit = KNOWN_FIELDS.get(key.lower(), (None, None))
            config = {
                "name": key.replace("_", " ").capitalize(),
                "unique_id": f"{uid}_{key}",
                # Frames without the field keep the last value
                "value_template": f"{{{{ (value_json.text | from_json).{key} "
                f"if value_json.text is defined and '\"{key}\"' in value_json.text else this.state }}}}",
                "state_class": "measurement",
                **common,
            }
            if device_class:
                config["device_class"] = device_class
            if unit:
                config["unit_of_measurement"] = unit
            self.discovery("sensor", f"{mac}_{key}", config)
        log.info("Home Assistant: announced sender %s (%s)", mac, ", ".join(sorted(fields)) or "no fields")

    def publish(self, topic, payload, retain=False):
        if not isinstance(payload, str):
            payload = json.dumps(payload)
        return self.client.publish(f"{self.base}/{topic}", payload, qos=1 if retain else 0, retain=retain)

    def publish_state(self):
        self.publish("bridge/state", "online" if self.info else "offline", retain=True)
        if self.info:
            self.publish("bridge/info", {**self.info, "peers": [mac.hex() for mac in self.peers]}, retain=True)

    def handle_message(self, topic, payload):
        name = topic[len(self.base) + 1 :]
        text = payload.decode(errors="replace").strip()
        if name == "bridge/channel/set":
            self.channel = parse_channel(text)
            self.command(SET_CHANNEL, bytes((self.channel,)), self.poll_info)
        elif name == "bridge/peer/add":
            self.add_peer(parse_mac(text))
            self.publish_state()
        elif name == "bridge/peer/remove":
            mac = parse_mac(text)
            if mac != BROADCAST and self.peers.pop(mac, None) is not None:
                self.command(DEL_PEER, mac)
                self.publish_state()
        elif name.endswith("/tx"):
            mac = parse_mac(name[:-3])
            result_topic = f"{mac.hex()}/tx/result"
            try:
                data = parse_tx(text)
                if not self.info:
                    raise ValueError("no connection to the ESP32-C3")
            except ValueError as exc:
                self.publish(result_topic, {"status": "error", "error": str(exc)})
                return
            self.add_peer(mac)
            self.command(
                SEND,
                mac + data,
                lambda error: self.publish(
                    result_topic, {"status": "error", "error": error} if error else {"status": "ok"}
                ),
            )

    # -- ESP32-C3

    def command(self, frame_type, body=b"", callback=None):
        self.commands.append((frame_type, body, callback))

    def add_peer(self, mac):
        """Unicast frames need an entry in the peer list of the ESP. The
        oldest automatic entry makes room for a new one."""
        if mac in self.peers:
            self.peers.move_to_end(mac)
            return
        if len(self.peers) >= MAX_PEERS:
            oldest = next((m for m, fixed in self.peers.items() if not fixed), None)
            if oldest is None:
                log.error("Peer list full, %s not added", mac.hex())
                return
            del self.peers[oldest]
            self.command(DEL_PEER, oldest)
        self.peers[mac] = False
        self.command(ADD_PEER, mac)

    def configure(self):
        log.info("Setting channel %d and %d peer(s)", self.channel, len(self.peers))
        self.command(SET_CHANNEL, bytes((self.channel,)))
        for mac in self.peers:
            self.command(ADD_PEER, mac)
        self.poll_info()

    def poll_info(self, error=None):
        self.next_poll = 0

    def write(self, frame_type, body=b""):
        self.seq = (self.seq + 1) & 0xFF
        self.port.write(encode_frame(frame_type, self.seq, body))
        return self.seq

    def handle_info(self, body):
        version, channel, mac, uptime, dropped = struct.unpack_from("<BB6sII", body)
        if version != PROTO_VERSION:
            if not self.reported_missing:
                log.error("Firmware uses protocol %d, expected %d: update it with flash-espnow", version, PROTO_VERSION)
                self.reported_missing = True
            return
        old, changed = self.info, False
        self.info = {
            "firmware": body[16:].decode(errors="replace"),
            "mac": mac.hex(),
            "channel": channel,
            "uptime": uptime,
            "dropped": dropped,
        }
        self.last_info = time.monotonic()
        self.reported_missing = False
        if old is None or uptime < old["uptime"]:
            log.info("ESP32-C3 %s, firmware %s", mac.hex(), self.info["firmware"])
            # Firmware and MAC on the device card
            self.publish_bridge_discovery()
            # Commands for the ESP before its restart are void
            self.commands.clear()
            self.pending = None
            self.configure()
            changed = True
        if changed or channel != old["channel"] or dropped != old["dropped"]:
            self.publish_state()

    def handle_rx(self, body):
        source, destination, rssi, channel = struct.unpack_from("<6s6sbB", body)
        data = body[14:]
        message = {
            "payload": data.hex(),
            "rssi": rssi,
            "channel": channel,
            "dst": destination.hex(),
            "broadcast": destination == BROADCAST,
        }
        text = printable(data)
        if text is not None:
            message["text"] = text
        # Discovery first: Home Assistant subscribes to the state topic with it
        self.publish_sender_discovery(source.hex(), numeric_fields(text))
        self.publish(f"{source.hex()}/rx", message)

    def handle_result(self, seq, body):
        command, code = struct.unpack_from("<Bi", body)
        if self.pending is None or self.pending[:2] != (command, seq):
            return
        self.finish(ESP_ERRORS.get(code, f"error 0x{code & 0xFFFFFFFF:x}") if code else None)

    def finish(self, error):
        command, _, callback, _ = self.pending
        self.pending = None
        if error and command != SEND:
            log.warning("Command 0x%02x failed: %s", command, error)
        if callback:
            callback(error)

    def receive(self):
        self.buffer += self.port.read(max(1, self.port.in_waiting))
        while True:
            end = self.buffer.find(0)
            if end < 0:
                break
            frame = bytes(self.buffer[:end])
            del self.buffer[: end + 1]
            if not frame:
                continue
            try:
                frame_type, seq, body = decode_frame(frame)
                if frame_type == INFO:
                    self.handle_info(body)
                elif frame_type == RX:
                    self.handle_rx(body)
                elif frame_type == RESULT:
                    self.handle_result(seq, body)
            except (ValueError, struct.error) as exc:
                # Also the boot messages of the ROM
                log.debug("Ignoring frame: %s", exc)
        if len(self.buffer) > MAX_FRAME:
            self.buffer.clear()

    def step(self):
        self.receive()

        while not self.messages.empty():
            topic, payload = self.messages.get()
            try:
                self.handle_message(topic, payload)
            except ValueError as exc:
                log.warning("%s: %s", topic, exc)

        now = time.monotonic()
        if self.pending and now > self.pending[3]:
            self.finish("timeout")
        if self.info and not self.pending and self.commands:
            frame_type, body, callback = self.commands.popleft()
            self.pending = (frame_type, self.write(frame_type, body), callback, now + COMMAND_TIMEOUT)
        if now >= self.next_poll:
            self.write(GET_INFO)
            self.next_poll = now + INFO_INTERVAL

        if now - (self.last_info or self.started) > INFO_TIMEOUT and not self.reported_missing:
            log.error("No answer from the ESP32-C3 on %s: no firmware? (flash-espnow)", self.cfg["device"])
            self.reported_missing = True
            self.info = None
            self.publish_state()

    def stop(self, *_):
        self.running = False

    def run(self):
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        self.port = serial.Serial(self.cfg["device"], timeout=0.05, write_timeout=2, exclusive=True)
        self.client.connect_async(self.cfg["mqtt_host"], self.cfg["mqtt_port"], keepalive=60)
        self.client.loop_start()
        try:
            while self.running:
                self.step()
        finally:
            # A clean disconnect does not trigger the last will
            self.info = None
            try:
                self.publish("bridge/state", "offline", retain=True).wait_for_publish(2)
            except (RuntimeError, ValueError):
                pass
            self.client.disconnect()
            self.client.loop_stop()


def load_config():
    with open("/etc/machine-id") as f:
        machine_id = f.read().strip()
    # Broker: the common one of /etc/default/gateway-mqtt, else MQTT_* of
    # gateway-telemetry
    broker = "GATEWAY_MQTT" if env("GATEWAY_MQTT_HOST") else "MQTT"
    login = "MQTT" if env("MQTT_USERNAME") else "GATEWAY_MQTT"
    return {
        "device": env("ESPNOW_DEVICE", "/dev/espnow"),
        "base_topic": env("ESPNOW_BASE_TOPIC", "espnow").replace("@GATEWAY_ID@", env("GATEWAY_ID", "iot-gateway")),
        "channel": parse_channel(env("ESPNOW_CHANNEL", "1")),
        "peers": [parse_mac(mac) for mac in env("ESPNOW_PEERS").split()],
        "client_id": f"espnow2mqtt-{machine_id}",
        "mqtt_host": env("ESPNOW_MQTT_HOST") or env(f"{broker}_HOST", "localhost"),
        "mqtt_port": int(env(f"{broker}_PORT") or 1883),
        # Login: MQTT_* of gateway-telemetry, else the common login of
        # /etc/default/gateway-mqtt (README "MQTT")
        "mqtt_username": env(f"{login}_USERNAME"),
        "mqtt_password": env(f"{login}_PASSWORD"),
        # Identifier of the gateway device in Home Assistant (gateway-telemetry)
        "device_id": machine_id,
        "ha_discovery": env("ESPNOW_HA_DISCOVERY", "1") == "1",
        "discovery_prefix": env("GATEWAY_HA_DISCOVERY_PREFIX") or env("HA_DISCOVERY_PREFIX", "homeassistant"),
        "device_name": env("ESPNOW_DEVICE_NAME", "IoT-Gateway (ESP-NOW)"),
    }


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    try:
        bridge = Bridge(load_config())
    except (OSError, ValueError) as exc:
        log.error("Configuration error: %s", exc)
        return 1
    try:
        bridge.run()
    except (OSError, serial.SerialException) as exc:
        log.error("%s: %s", bridge.cfg["device"], exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
