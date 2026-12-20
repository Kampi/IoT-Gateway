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
        self.client.on_message = lambda client, userdata, msg: self.messages.put((msg.topic, msg.payload))

    # -- MQTT

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code != 0:
            log.error("Failed to connect to the MQTT broker: %s", reason_code)
            return
        log.info("Connected to the MQTT broker at %s:%d", self.cfg["mqtt_host"], self.cfg["mqtt_port"])
        for topic in ("+/tx", "bridge/channel/set", "bridge/peer/add", "bridge/peer/remove"):
            client.subscribe(f"{self.base}/{topic}", qos=1)
        self.publish_state()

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
    return {
        "device": env("ESPNOW_DEVICE", "/dev/espnow"),
        "base_topic": env("ESPNOW_BASE_TOPIC", "espnow").replace("@GATEWAY_ID@", env("GATEWAY_ID", "iot-gateway")),
        "channel": parse_channel(env("ESPNOW_CHANNEL", "1")),
        "peers": [parse_mac(mac) for mac in env("ESPNOW_PEERS").split()],
        "client_id": f"espnow2mqtt-{machine_id}",
        "mqtt_host": env("ESPNOW_MQTT_HOST") or env("MQTT_HOST", "localhost"),
        "mqtt_port": int(env("MQTT_PORT") or 1883),
        "mqtt_username": env("MQTT_USERNAME"),
        "mqtt_password": env("MQTT_PASSWORD"),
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
