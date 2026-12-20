# ESP32_ESPNOW - ESP-NOW temperature sensor simulator

Simple example and test firmware for the gateway's ESP-NOW path
(`firmware/ESP32-C3`, `espnow2mqtt`). It broadcasts random temperature and
humidity values as JSON every 10 s and prints messages from the gateway.

```text
ESP32 --ESP-NOW--> ESP32-C3 (IoT-Gateway) --USB--> espnow2mqtt --MQTT--> broker
```

`CHANNEL` in `src/main.cpp` must be the channel of the gateway
(`ESPNOW_CHANNEL`, default 1). No Wi-Fi network and no pairing needed.

## Build and flash

Same hardware as `ESP32_LoRa` (ESP-WROVER-KIT), PlatformIO with ESP-IDF:

```bash
pio run -e debug -t upload --upload-port /dev/ttyUSB1
pio device monitor --port /dev/ttyUSB1
```

## Test

The console shows the MAC address at the start, e.g. `a0b1c2d3e4f5`.

```bash
# Values of all ESP-NOW devices
mosquitto_sub -h <broker> -v -t 'espnow/+/rx'

# Message to the ESP32: "read" sends new values at once
mosquitto_pub -h <broker> -t espnow/a0b1c2d3e4f5/tx -m '{"text": "read"}'
```

Received on MQTT, the JSON of the sensor is in `text`:

```json
{"payload": "7b226964...", "rssi": -48, "channel": 1, "dst": "ffffffffffff", "broadcast": true,
 "text": "{\"id\":3,\"temperature\":22.14,\"humidity\":49.70}"}
```

Home Assistant (`configuration.yaml`), Jinja template of an MQTT sensor:

```yaml
mqtt:
  sensor:
    - name: "ESP-NOW Temperature"
      state_topic: "espnow/a0b1c2d3e4f5/rx"
      value_template: "{{ (value_json.text | from_json).temperature }}"
      unit_of_measurement: "°C"
      device_class: temperature
```

If nothing arrives: check the channel on both sides
(`mosquitto_sub -h <broker> -t espnow/bridge/info`).
