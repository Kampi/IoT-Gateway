# ESP32-C3 - ESP-NOW bridge

Firmware of the ESP32-C3 (ESP32-C3-WROOM-02U-N4, M1801) on the gateway, port 4
of the USB hub. It is a plain radio bridge without settings of its own:

```text
ESP-NOW device <--2.4 GHz--> ESP32-C3 <--USB--> espnow2mqtt (CM4) <--MQTT--> broker
```

`espnow2mqtt` (Yocto recipe
`os/layers/meta-iot-gateway-os/recipes-connectivity/gateway-espnow`) sets the
channel and the peers again after every restart of the ESP32-C3. The MQTT
topics are described in the README of the layer, section "ESP-NOW".

## Build and flash

PlatformIO with ESP-IDF. The Yocto build does not compile this firmware, it
installs the image that is checked in with the recipe. After a change:

```bash
cd os
make espnow-firmware        # pio run + copy espnow-bridge.bin into the layer
```

Increase `version.txt` first, the gateway publishes it on `espnow/bridge/info`.

- **On the gateway:** `flash-espnow [image]` (esptool over USB)
- **From a PC** (ESP32-C3 board on USB): `pio run -t upload`

The log goes to UART0 (header X1801, 115200 baud), never to USB.

The workflow `.github/workflows/esp32-c3-firmware.yaml` builds the firmware
after every change and keeps the outputs as artifact. A tag
`esp32-c3-v<version.txt>` publishes them as GitHub release. The image of
GatewayOS is still the one from `make espnow-firmware`.

## Protocol

USB Serial/JTAG port (`303a:1001`, the baud rate has no meaning). Frames are
COBS encoded and separated by `0x00`:

```text
0x00 | COBS( type u8 | seq u8 | body | crc16 u16 ) | 0x00
```

CRC-16/CCITT-FALSE over type, seq and body. All integers are little endian.
Anything that is not a valid frame (boot messages of the ROM) is ignored.

| Type | Direction | Body |
| --- | --- | --- |
| `0x01` INFO | ESP → CM4 | version u8, channel u8, MAC[6], uptime in s u32, dropped frames u32, firmware version |
| `0x02` RX | ESP → CM4 | source MAC[6], destination MAC[6], RSSI i8, channel u8, data (up to 1470 bytes) |
| `0x03` RESULT | ESP → CM4 | command u8, `esp_err_t` i32, `seq` = `seq` of the command |
| `0x81` GET_INFO | CM4 → ESP | - (answer: INFO) |
| `0x82` SET_CHANNEL | CM4 → ESP | channel u8 (1 to 13) |
| `0x83` ADD_PEER | CM4 → ESP | MAC[6] |
| `0x84` DEL_PEER | CM4 → ESP | MAC[6] |
| `0x85` SEND | CM4 → ESP | MAC[6], data (up to 1470 bytes, 250 for ESP-NOW v1 devices) |

The result of `SEND` is sent after the MAC layer ACK of the peer (`ESP_FAIL`
without one). Broadcasts are never acknowledged. Encrypted peers are not
supported.

## Code style

`.clang-format` in this directory, see [Editor and Code Style](../../README.md#editor-and-code-style).
