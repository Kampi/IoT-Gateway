<div align="center">

# IoT-Gateway

**Open-source smart home and IoT gateway based on the Raspberry Pi Compute Module 4**

This project takes part in the 9th PCBWay Project Design Contest.<br>
**[Like it? Take a look and vote for it on PCBWay](https://www.pcbway.com/project/shareproject/IoT_Gateway_The_Open_Source_Smart_Home_Hub_Based_on_the_Raspberry_Pi_CM4_bdc1ebe6.html)**

[![License](https://img.shields.io/badge/License-GPL--3.0--or--later-blue.svg)](LICENSE)
[![PCB](https://github.com/Kampi/IoT-Gateway/actions/workflows/hw-pcb.yaml/badge.svg)](https://github.com/Kampi/IoT-Gateway/actions/workflows/hw-pcb.yaml)
[![Documentation](https://img.shields.io/badge/Documentation-HTML-007ec6?longCache=true&style=flat&logo=asciidoctor&colorA=555555)](https://Kampi.github.io/IoT-Gateway/)

![IoT-Gateway in its 3D-printed enclosure](docs/images/Device.png)

</div>

## Table of Contents

- [About](#about)
- [Features](#features)
- [Repository Layout](#repository-layout)
- [Hardware](#hardware)
  - [Antennas](#antennas)
- [Software](#software)
  - [First Start](#first-start)
  - [Building the OS](#building-the-os)
  - [Wi-Fi Configuration (nmcli)](#wi-fi-configuration-nmcli)
  - [Flashing Station (Raspberry Pi)](#flashing-station-raspberry-pi)
  - [Firmware](#firmware)
    - [nRF5340 - OpenThread RCP](#nrf5340---openthread-rcp)
    - [ESP32-C3 - ESP-NOW bridge](#esp32-c3---esp-now-bridge)
    - [nRF54L15 - Matter test light](#nrf54l15---matter-test-light)
    - [Thread-Tealight - Matter tealight](#thread-tealight---matter-tealight)
    - [ESP32 LoRa - LoRaWAN test sensor](#esp32-lora---lorawan-test-sensor)
    - [ESP32 BLE - BLE test sensor](#esp32-ble---ble-test-sensor)
    - [ESP32 ESP-NOW - ESP-NOW test sensor](#esp32-esp-now---esp-now-test-sensor)
    - [Editor and Code Style](#editor-and-code-style)
- [Resources](#resources)
- [License](#license)
- [Maintainer](#maintainer)

## About

The IoT-Gateway connects the radio protocols of a smart home to one device: LoRaWAN, wireless M-Bus, Zigbee, Thread,
ESP-NOW, Wi-Fi and Bluetooth. A Raspberry Pi Compute Module 4 runs GatewayOS, a Yocto-based Linux with RAUC
over-the-air updates. The radio modules are connected to the CM4 by UART and USB, the antennas are mounted on SMA
panel connectors of the 3D-printed enclosure.

The board is built with **KiCad** and uses a **CI/CD pipeline** with **KiBot** for reproducible documentation,
manufacturing and release data. Please check the [wiki](https://github.com/Kampi/IoT-Gateway/wiki) for more
information about the project.

## Features

| Area | Details |
| ---- | ------- |
| Compute | Raspberry Pi Compute Module 4, NVMe SSD in an M.2 socket (M key) |
| Radio | LoRaWAN concentrator (RAK5146), wireless M-Bus (iM891A-XL, optional), Zigbee (RF-BM-2652P2I), Thread (BT40E), ESP-NOW (ESP32-C3), Wi-Fi and Bluetooth of the CM4 |
| Network | Ethernet with optional PoE |
| Interfaces | GPIO, I2C and RS485 on pluggable terminal blocks, USB-A, status LEDs |
| Power | DC input with surge and reverse polarity protection, PoE, backup battery with charger and protection, input monitoring (INA219) |
| Enclosure | 3D-printed, slide-in front and rear panels, snap-fit lid |

**Hardware workflow:**

- Automated generation of Gerber, BoM and documentation via KiBot
- Workflow stages (DRAFT -> PRELIMINARY -> CHECKED -> RELEASED) for structured releases
- Changelog of every hardware revision in [gateway/CHANGELOG.md](gateway/CHANGELOG.md)

## Repository Layout

| Path | Content |
| ---- | ------- |
| `.github` | GitHub Actions workflows and agent skills |
| `3d-print` | Bambu Studio project of the enclosure |
| `cad` | [Fusion project and STEP models](cad/README.md) of the enclosure |
| `docs` | Block diagram, calculations, [logo](docs/logo) and [pictures](docs/images) of the device and the PCB, content of the [website](https://kampi.github.io/IoT-Gateway/) (`pages.json`), [wiki](https://github.com/Kampi/IoT-Gateway/wiki) as git submodule (`wiki`) |
| `firmware` | Firmware of the radio coprocessors and test devices |
| `gateway` | KiCad project of the PCB and its changelog |
| `os` | GatewayOS (Yocto layers and build system) |
| `scripts` | Helper scripts for CI/CD, setup of the flashing station, Home Assistant and Node-RED examples |

## Hardware

![Top view of the IoT-Gateway PCB](docs/images/PCB.png)

### Antennas

All radio modules have a U.FL (I-PEX MHF1) connector. The CM4 (M901) has no external antenna for now and uses its
internal PCB antenna (default setting). The board has no RF connector, the antennas are mounted on SMA
panel connectors of the enclosure and connected to the modules with pigtails (U.FL plug to SMA female bulkhead).

| Reference | Module | Band | Antenna | Pigtail |
| --------- | ------ | ---- | ------- | ------- |
| AE1001 | M1001 RAKwireless RAK5146-220 (LoRa) | 868 MHz | Pulse Electronics `W1063M` | Taoglas `CAB.01038` |
| AE1101 | M1101 RF-star RF-BM-2652P2I (Zigbee) | 2.4 GHz | Fanstel `ANT020` | Included with the antenna |
| AE1201 | M1201 Fanstel BT40E (Thread) | 2.4 GHz | Fanstel `ANT020` | Included with the antenna |
| AE1301 | M1301 IMST iM891A-XL (wireless M-Bus, option `+WMBUS`) | 868 MHz | Pulse Electronics `W1063M` | Taoglas `CAB.01038` |
| AE1801 | M1801 Espressif ESP32-C3-WROOM-02U | 2.4 GHz | Fanstel `ANT020` | Included with the antenna |

**Alternatives:**

- 868 MHz: Taoglas `TI.08.A.0111` (168 mm whip) or `TI.08.C.0111` (54 mm)
- 2.4 GHz: Taoglas `GW.26.0111` (30 mm) with the pigtail Taoglas `CAB.01038`
- Pigtail: TE Connectivity / Linx `CSH-SGFB-200-UFFR` (200 mm instead of 150 mm)

**Notes:**

- The CM4 is only certified with the Raspberry Pi antenna kit `SC0480`. Use it if an antenna is added later and switch the CM4 to the external antenna with `dtparam=ant2` in `config.txt`
- Don't exceed the maximum antenna gain given in the datasheet of the module
- LoRa and wireless M-Bus share the 868 MHz band, Zigbee, Thread and ESP32 share the 2.4 GHz band.
  Mount the antennas of the same band as far apart as possible
- The cable of `ANT020` is 100 mm long, the pigtail `CAB.01038` 150 mm. Check the lengths against the enclosure

## Software

### First Start

The gateway is set up in the browser. On the first start it opens the access point `Gateway-Setup` to choose the Wi-Fi
network. Everything else is set on its web page in the LAN, for example the MQTT broker, Home Assistant and the updates.
See [Getting Started](https://github.com/Kampi/IoT-Gateway/wiki/Getting-Started#4-first-start) for all steps.

![Setup of the gateway in the browser in six steps](docs/images/Setup.png)

### Building the OS

The gateway OS (GatewayOS 2.x for the Raspberry Pi CM4, IoT-Gateway rev
2.0.0) is built with Yocto/OpenEmbedded from the `os` directory using the
provided `Makefile`. Rev 1.x boards use GatewayOS 1.x from the commit
[`594efd9`](https://github.com/Kampi/IoT-Gateway/tree/594efd97e76101825b3e76dcf424cb340f616180).

```bash
cd os

# One-time: install the Yocto/OpenEmbedded build dependencies on this host
make setup

# Clone the layers (Scarthgap / 5.0, meta-raspberrypi, meta-rauc) via `repo`
make repo

# Initialize the Yocto build environment from the template of the layer
TEMPLATECONF=$PWD/layers/meta-iot-gateway-os/conf/templates/gateway-os \
    source layers/openembedded-core/oe-init-build-env build

# Build the gateway image and the RAUC update bundle
bitbake gateway-os-image gateway-os-bundle

# Write the image to a CM4 on the CM4 IO Board (nRPIBOOT jumper fitted)
make flash
```

The resulting image is located in `build/deploy/images/raspberrypi4-64/`.
Use `make clean` to remove the `.repo`/`export` checkout and the `tmp`/`deploy`
build output.

See [os/layers/meta-iot-gateway-os/README.md](os/layers/meta-iot-gateway-os/README.md)
for layer details and configuration variables.

### Wi-Fi Configuration (nmcli)

The gateway image ships with NetworkManager and its `nmcli` CLI for Wi-Fi
provisioning.

```bash
# List available Wi-Fi networks
nmcli device wifi list

# Connect to a Wi-Fi network
nmcli device wifi connect "<SSID>" password "<PASSWORD>"

# Show configured/active connections
nmcli connection show

# Check Wi-Fi radio status
nmcli radio wifi
```

### Flashing Station (Raspberry Pi)

The gateway has no USB device port: the CM4 is programmed on the CM4 IO
Board and then fitted into the gateway, all later updates run over the air
with RAUC. `scripts/raspberry-pi/setup-flash-station.sh` turns a Raspberry Pi
(Raspberry Pi OS / Debian 12 with NetworkManager) with a CM4 IO Board into a
flashing station and the server for RAUC OTA bundles: `rpiboot` (usbboot),
`bmap-tools`, `flash-cm4` (bootloader EEPROM configuration + wic image), a
static network on `eth0` (no default route) and nginx (`/var/www/html`,
bundles in `bundles/`, images in `images/`). It can be run again at any time.

```bash
# on the Pi (uplink via Wi-Fi, gateway on eth0)
sudo ./setup-flash-station.sh
# CM4 on the IO Board, nRPIBOOT jumper fitted, USB slave port to the Pi
flash-cm4 --image /var/www/html/images/gateway-os-image-raspberrypi4-64.rootfs.wic.bz2
```

Settings such as `ETH_IFACE` or `GATEWAY_ADDRESS` via environment variables
(`--help`). See
[os/layers/meta-iot-gateway-os/docs/flashing-cm4.md](os/layers/meta-iot-gateway-os/docs/flashing-cm4.md).

### Firmware

#### nRF5340 - OpenThread RCP

`firmware/nRF5340` runs Nordic's OpenThread coprocessor (RCP) sample on the
nRF5340's network core, talking Spinel over HDLC-over-UART to `otbr-agent`
on the CM4 (UART2). The workspace is a self-contained `west` setup -
the nRF Connect SDK is fetched on demand and never vendored into git.

```bash
cd firmware/nRF5340

# One-time: fetch the nRF Connect SDK / Zephyr workspace
make setup

# Build for the stock nRF5340-DK and flash it
make build
make flash

# Once the carrier board's schematic is final and the pin overlay updated
make build TARGET=gateway
```

See [firmware/nRF5340/README.md](firmware/nRF5340/README.md) for the full
workspace layout, prerequisites, and board overlay details.

#### ESP32-C3 - ESP-NOW bridge

`firmware/ESP32-C3` is the firmware of the gateway's ESP32-C3: it forwards
ESP-NOW frames over USB to `espnow2mqtt` on the CM4 and sends frames for it.
PlatformIO with ESP-IDF. The image of GatewayOS contains the built firmware:

```bash
cd os
make espnow-firmware     # build it and copy it into the Yocto layer
```

See [firmware/ESP32-C3/README.md](firmware/ESP32-C3/README.md) for the
protocol between the ESP32-C3 and the gateway.

#### nRF54L15 - Matter test light

`firmware/device/nRF54L15_Matter` turns an nRF54L15-DK into a Matter-over-Thread
light bulb that joins the gateway's Thread network and is added to Home
Assistant via Matter. It builds against an installed nRF Connect SDK
(`~/ncs/v3.3.4` by default).

```bash
cd firmware/device/nRF54L15_Matter
make build
make erase-flash
```

See [firmware/device/nRF54L15_Matter/README.md](firmware/device/nRF54L15_Matter/README.md)
for commissioning with Home Assistant.

#### Thread-Tealight - Matter tealight

`firmware/device/Thread-Tealight` is a battery-powered LED tealight with the
nRF54L15. It joins the gateway's Thread network as a sleepy end device and is
added to Home Assistant via Matter as a dimmable light with a candle effect. The
project is a git submodule and contains the PCB, the enclosure and the firmware.
It builds against an installed nRF Connect SDK (`~/ncs/v3.0.0` by default).

```bash
git submodule update --init firmware/device/Thread-Tealight
cd firmware/device/Thread-Tealight/firmware
make build
make erase-flash
```

See [Thread-Tealight/firmware](https://github.com/Kampi/Thread-Tealight/blob/main/firmware/README.md)
for the toolchain, the pairing and the operation.

#### ESP32 LoRa - LoRaWAN test sensor

`firmware/device/ESP32_LoRa` turns an ESP-WROVER-KIT with a RAK3172 module
into a LoRaWAN sensor that joins ChirpStack via OTAA (EU868, class A) through
the gateway's RAK5146 concentrator and sends a random temperature every 20 s
(deep sleep in between). PlatformIO with ESP-IDF, RAK3172 driver as git
submodule.

```bash
cd firmware/device/ESP32_LoRa
git submodule update --init components/RAK3172
pio run -e debug -t upload --upload-port /dev/ttyUSB1
```

See [firmware/device/ESP32_LoRa/README.md](firmware/device/ESP32_LoRa/README.md)
for the wiring, the OTAA keys and the ChirpStack device profile.

#### ESP32 BLE - BLE test sensor

`firmware/device/ESP32_BLE` turns an ESP-WROVER-KIT into a BLE temperature
and humidity sensor that broadcasts BTHome v2 advertisements every 10 s.
Theengs Gateway on the gateway decodes them and publishes the sensor to Home
Assistant via MQTT discovery. PlatformIO with ESP-IDF.

```bash
cd firmware/device/ESP32_BLE
pio run -e debug -t upload --upload-port /dev/ttyUSB1
```

See [firmware/device/ESP32_BLE/README.md](firmware/device/ESP32_BLE/README.md)
for the advertisement format.

#### ESP32 ESP-NOW - ESP-NOW test sensor

`firmware/device/ESP32_ESPNOW` is a simple ESP-NOW example for an
ESP-WROVER-KIT: it broadcasts a random temperature and humidity every 10 s,
the gateway publishes them on `espnow/<mac>/rx`. PlatformIO with ESP-IDF.

```bash
cd firmware/device/ESP32_ESPNOW
pio run -e debug -t upload --upload-port /dev/ttyUSB1
```

See [firmware/device/ESP32_ESPNOW/README.md](firmware/device/ESP32_ESPNOW/README.md)
for a test with `mosquitto_sub` and Home Assistant.

#### Editor and Code Style

The editor uses clangd (`llvm-vs-code-extensions.vscode-clangd`) for all firmware projects. Each project has a
`.clangd` with its settings and a `.clang-format` with its code style. clangd needs the `compile_commands.json` of
the project. The builds with the nRF Connect SDK create it, the PlatformIO projects need:

```bash
scripts/python/create-compiledb.py firmware/device/ESP32_BLE    # without a path: all projects
```

`scripts/bash/check-format.sh` checks the code style of all projects with clang-format 23.1, `--fix` corrects it.

## Resources

- [KiBot Template](https://github.com/nguyen-v/KDT_Hierarchical_KiBot)
- [KiCad Project Template](https://github.com/Kampi/Template-Project)

## License

The project is licensed under the [GNU General Public License](LICENSE), version 3 or (at your option) any later version
(`GPL-3.0-or-later`). GatewayOS (`os`) is an exception, it is licensed under the
[MIT license](os/layers/meta-iot-gateway-os/COPYING.MIT). Third-party files and the submodules keep their own license,
for example the files of the nRF Connect SDK in `firmware/device/nRF54L15_Matter`. The license notice in the file
applies. The Zigbee firmware in the GatewayOS image is built from the TI SimpleLink SDK, its
[license](os/layers/meta-iot-gateway-os/recipes-connectivity/cc2652p-firmware/files/LICENSE.TI-SimpleLink-SDK) only
allows the use with TI devices.

## Maintainer

- [Daniel Kampert](mailto:DanielKampert@kampis-elektroecke.de)
