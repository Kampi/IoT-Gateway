<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Daniel Kampert -->

# meta-iot-gateway-os

Yocto/OpenEmbedded layer for the IoT Gateway OS (GatewayOS 2.x) on the
[Raspberry Pi Compute Module 4][cm4] (IoT-Gateway rev 2.0.0): a headless,
multi-protocol IoT gateway (LoRaWAN, Zigbee, Wireless M-Bus, Bluetooth LE,
Thread/Matter) that publishes everything via MQTT to Home Assistant.

Rev 1.x boards stay on GatewayOS 1.x (commit [`594efd9`](https://github.com/Kampi/IoT-Gateway/tree/594efd97e76101825b3e76dcf424cb340f616180)).

[cm4]: https://www.raspberrypi.com/products/compute-module-4/

- **Yocto release:** Scarthgap (5.0)
- **Machine:** `raspberrypi4-64` (`meta-raspberrypi`, covers the CM4)
- **Distro:** `gateway-os` (`conf/distro/gateway-os.conf`)
- **Image:** `gateway-os-image` (`recipes-core/images/gateway-os-image.bb`)

**CM4 variant:** with wireless (Wi-Fi/BT for the LAN uplink, Theengs and the
captive portal) and at least 8 GB eMMC (two 2 GiB rootfs slots plus DATA,
`GATEWAY_ROOTFS_SLOT_SIZE`). RAM: the services need about 500-700 MB
(estimate), 1 GB works with little headroom, 2 GB is recommended (e.g.
CM4102008 / CM4102016).

---

## Table of Contents

- [meta-iot-gateway-os](#meta-iot-gateway-os)
  - [Building](#building)
  - [Flashing](#flashing)
  - [Configuration Variables](#configuration-variables)
  - [Board variants](#board-variants)
  - [Hardware](#hardware)
    - [Pin assignment](#pin-assignment)
    - [UARTs](#uarts)
    - [Module reset](#module-reset)
    - [Battery and sensors](#battery-and-sensors)
    - [Ready LED and power button](#ready-led-and-power-button)
    - [USB](#usb)
    - [RS485](#rs485)
  - [Protocol Stack](#protocol-stack)
    - [LoRaWAN](#lorawan)
    - [Zigbee](#zigbee)
    - [Wireless M-Bus](#wireless-m-bus)
    - [Bluetooth LE](#bluetooth-le)
    - [ESP-NOW](#esp-now)
    - [Thread](#thread)
    - [MQTT](#mqtt)
    - [GPIO header](#gpio-header)
    - [Radio channels](#radio-channels)
  - [Networking](#networking)
  - [Security](#security)
    - [Firewall](#firewall)
  - [Updates (RAUC)](#updates-rauc)
  - [System](#system)
  - [Watchdog](#watchdog)
  - [Logging](#logging)
  - [Backup](#backup)
  - [Maintainer](#maintainer)

---

## Building

Dependencies (all `scarthgap`): `openembedded-core`, `meta-yocto`,
`meta-openembedded` (`meta-oe`, `meta-python`, `meta-networking`,
`meta-multimedia`, `meta-filesystems`), `meta-raspberrypi`, `meta-rauc`
(`os/local_manifest.xml`, fetched by `make repo` in `os/`). A checkout of
GatewayOS 1.x has other layers in `os/layers/`: remove `os/.repo` and
`os/layers` (except `meta-iot-gateway-os`) once before `make repo`.

Create the build directory from the template of this layer
(`conf/templates/gateway-os/`: `local.conf.sample`, `bblayers.conf.sample`,
configuration for the mainboard with an example address of the MQTT broker, for
the CM4 IO Board set `GATEWAY_BOARD = "cm4io"`):

```bash
cd os
make repo
TEMPLATECONF=$PWD/layers/meta-iot-gateway-os/conf/templates/gateway-os \
    source layers/openembedded-core/oe-init-build-env build
bitbake gateway-os-image       # wic image (first flash on the CM4 IO Board)
bitbake gateway-os-bundle      # RAUC update bundle, see "Updates (RAUC)"
```

The gateway settings are at the end of `local.conf`. Artifacts:
`build/deploy/images/raspberrypi4-64/` (`gateway-os-image-raspberrypi4-64.rootfs.wic.bz2`
+ `.wic.bmap`, `gateway-os-bundle-raspberrypi4-64.raucb`).

`make dtb` rebuilds only the devicetree (`broadcom/iot-gateway-cm4.dtb`)
from the kernel sources of the last build.

---

## Flashing

The gateway has no USB device port: the CM4 gets its first image on the
[CM4 IO Board][cm4io] and is then fitted into the gateway. All later updates
run over the air with RAUC. A gateway that does not boot any more is
recovered the same way (remove the CM4, flash it again).

[cm4io]: https://www.raspberrypi.com/products/compute-module-4-io-board/

1. CM4 on the IO Board, jumper `nRPIBOOT` (J2) fitted, USB slave port (J11)
   to the host, power on.
2. `make flash` in `os/` (or `scripts/flash-cm4.sh`, `flash-cm4` on the
   flashing station). The script
   - writes the bootloader EEPROM configuration `os/scripts/cm4/boot.conf`
     (`BOOT_ORDER=0xf1` = eMMC only, `POWER_OFF_ON_HALT=1`, no self update)
     with `rpiboot -d recovery` ([usbboot][usbboot]),
   - exposes the eMMC as USB drive (`rpiboot -d mass-storage-gadget64`),
   - writes the newest `gateway-os-image-*.wic.bz2` with `bmaptool`
     (only the used blocks, `--image` / `--device` to choose).
3. Remove the jumper, fit the CM4 into the gateway. The first boot grows
   `DATA` to the rest of the eMMC (`/sbin/preinit`).

Options: `--no-eeprom` (image only), `--eeprom-only`, `--yes` (no question
before writing). Needs `rpiboot` (built from `raspberrypi/usbboot`,
`USBBOOT_DIR`) and `bmap-tools` on the host.

**Flashing station:** `scripts/raspberry-pi/setup-flash-station.sh` (repository
root) turns a Raspberry Pi with the CM4 IO Board into a flashing station:
builds `rpiboot`, installs `bmap-tools` and `flash-cm4`, a static network
`192.168.0.1/24` on `eth0` towards a gateway on the bench and nginx as RAUC
bundle server (`/var/www/html/bundles/`, `GATEWAY_UPDATE_SERVER =
"http://192.168.0.1"`).

Details, re-flash and troubleshooting: [docs/flashing-cm4.md](docs/flashing-cm4.md).

[usbboot]: https://github.com/raspberrypi/usbboot

---

---

## Configuration Variables

Set in `build/conf/local.conf`. The gateway has no MQTT broker of its own,
only clients. Point **all** of them to the broker that Home Assistant /
ChirpStack use (the defaults `localhost` only work with a broker added to the
image):

```bitbake
GATEWAY_BOARD           = "cm4io"
CHIRPSTACK_MQTT_SERVER  = "tcp://192.168.1.10:1883"
ZIGBEE2MQTT_MQTT_SERVER = "mqtt://192.168.1.10"
WMBUSMETERS_MQTT_SERVER = "192.168.1.10"
THEENGS_MQTT_HOST       = "192.168.1.10"
TELEMETRY_MQTT_HOST     = "192.168.1.10"
```

A broker with a login: `os/secrets/mqtt.conf` (see [MQTT login](#mqtt-login)).

<!-- USER_CONFIG_START -->

| Variable | Default | Description | Recipe |
| --- | --- | --- | --- |
| `GATEWAY_BOARD` | `mainboard` | Target hardware: "mainboard" (IoT-Gateway PCB rev 2.0.0 with the CM4, see gateway/) or "cm4io" (CM4 on the Raspberry Pi CM4 IO Board as dev setup, nRF5340-DK as Thread RCP on UART2) | `gateway-os.conf` |
| `GATEWAY_KEYS_DIR` | `${TOPDIR}/../keys` | Folder with the signing keys (rauc/, nrf5340/), default: public debug keys in os/keys | `gateway-os.conf` |
| `GATEWAY_SECRETS_DIR` | `${TOPDIR}/../secrets` | Folder with the local secrets (mqtt.conf), ignored by git except the README and the samples | `gateway-os.conf` |
| `GATEWAY_ROOTFS_SLOT_SIZE` | `2048` | Size of each of the two rootfs slots in MiB (A/B updates with RAUC) | `gateway-os.conf` |
| `OTBR_BORDER_AGENT_PORT` | `31191` | UDP port of the Thread Border Agent (MeshCoP commissioning), opened by gateway-firewall | `gateway-os.conf` |
| `OTBR_TREL_PORT` | `31192` | UDP port of TREL (Thread over the infrastructure link), opened by gateway-firewall | `gateway-os.conf` |
| `CC2652P_BSL_DEVICE` | `/dev/zigbee` | Serial device of the CC2652P for flash-cc2652p (ROM bootloader) | `cc2652p-firmware_20250321.bb` |
| `CC2652P_BSL_BAUD` | `500000` | Baud rate of flash-cc2652p (ROM bootloader, auto baud up to 1.5 Mbaud) | `cc2652p-firmware_20250321.bb` |
| `CHIRPSTACK_MQTT_SERVER` | `tcp://localhost:1883` | MQTT broker URL for ChirpStack Gateway Bridge (e.g. tcp://192.168.1.10:1883) | `chirpstack-gateway-bridge_4.0.11.bb` |
| `ESPNOW_USB_PATH` | `${GATEWAY_USB_HUB}.4` | USB port (sysfs name) of the ESP32-C3 for /dev/espnow (empty = any port, CM4 IO Board) | `gateway-espnow_1.0.bb` |
| `ESPNOW_CHANNEL` | `1` | Wi-Fi channel of ESP-NOW (1..13), all peers must use the same channel | `gateway-espnow_1.0.bb` |
| `ESPNOW_PEERS` | `` | MAC addresses that always stay in the ESP-NOW peer list (space separated) | `gateway-espnow_1.0.bb` |
| `ESPNOW_BASE_TOPIC` | `espnow` | MQTT base topic of espnow2mqtt, @GATEWAY_ID@ = gateway ID (unique per gateway) | `gateway-espnow_1.0.bb` |
| `ESPNOW_MQTT_HOST` | `` | MQTT broker host for espnow2mqtt (empty = same as gateway-telemetry, TELEMETRY_MQTT_HOST) | `gateway-espnow_1.0.bb` |
| `ESPNOW_HA_DISCOVERY` | `1` | Home Assistant MQTT discovery of the bridge and of every sender (RSSI, last seen, numbers of a JSON payload), 1/0 | `gateway-espnow_1.0.bb` |
| `ESPNOW_DEVICE_NAME` | `IoT-Gateway (ESP-NOW)` | Name of the ESP-NOW bridge device in Home Assistant, parent of all ESP-NOW senders | `gateway-espnow_1.0.bb` |
| `GATEWAY_FIREWALL_TCP_PORTS` | `` | Additional TCP ports open on all interfaces but uap0, space separated (e.g. 8080 for the Zigbee2MQTT frontend) | `gateway-firewall_1.0.bb` |
| `GATEWAY_FIREWALL_UDP_PORTS` | `` | Additional UDP ports open on all interfaces but uap0, space separated | `gateway-firewall_1.0.bb` |
| `GATEWAY_FIREWALL_OTBR_REST_HOSTS` | `` | Hosts that may use the REST API of the Thread border router (8081/tcp), IPv4/IPv6 addresses or prefixes, space separated (e.g. "192.168.1.10 fd00::10"). Empty = every host in the LAN. On the gateway: /etc/default/gateway-firewall | `gateway-firewall_1.0.bb` |
| `LORA_SERVER_ADDRESS` | `localhost` | Address of the ChirpStack Gateway Bridge (Semtech UDP server) | `lora-packet-forwarder_2.1.0.bb` |
| `LORA_USB_PATH` | `${GATEWAY_USB_HUB}.3` | USB port (sysfs name) of the RAK5146 for /dev/lora (empty = any port, CM4 IO Board) | `lora-packet-forwarder_2.1.0.bb` |
| `NRF5340_FW_SRC` | `${TOPDIR}/../../firmware/nRF5340` | nRF5340 firmware sources (west manifest app/west.yml, configs, overlays) | `nrf5340-rcp-firmware_2.7.0.bb` |
| `NRF5340_DFU_KEY` | `${GATEWAY_KEYS_DIR}/nrf5340/dfu_signing_key.pem` | MCUboot signing key of the nRF5340 (Ed25519, see os/keys/README.md) | `nrf5340-rcp-firmware_2.7.0.bb` |
| `GATEWAY_SSH_AUTHORIZED_KEYS` | `${GATEWAY_KEYS_DIR}/gateway_ed25519.pub` | Public SSH key(s) allowed to log in as root (authorized_keys format). Empty = no key in the image, the user adds one on the web page | `openssh_%.bbappend` |
| `OTBR_INFRA_IFACE` | `${GATEWAY_WIFI_IFACE}` | Network interface connected to the backbone (IP) network with IPv6 | `ot-br-posix_%.bbappend` |
| `OTBR_INFRA_IPV6_ADDRESS` | `fd8f:e72d:8065:0:3f1e:f55:3464:19db/64` | Fixed IPv6 address/prefix length of the gateway on OTBR_INFRA_IFACE, next hop of the LAN router's route to OTBR_OMR_PREFIX (empty = none) | `ot-br-posix_%.bbappend` |
| `OTBR_RCP_DEVICE` | `/dev/thread` | Thread RCP device path (nRF5340 flashed with OpenThread RCP firmware, connected via UART2 of the CM4) | `ot-br-posix_%.bbappend` |
| `THEENGS_MQTT_HOST` | `localhost` | MQTT broker host for Theengs Gateway (Bluetooth LE to MQTT, e.g. 192.168.1.10) | `theengs-gateway_1.8.0.bb` |
| `THEENGS_MEMORY_HIGH` | `160M` | systemd MemoryHigh= of TheengsGateway (memory is reclaimed above it) | `theengs-gateway_1.8.0.bb` |
| `THEENGS_MEMORY_MAX` | `256M` | systemd MemoryMax= of TheengsGateway (OOM kill and restart above it) | `theengs-gateway_1.8.0.bb` |
| `OTBR_OMR_PREFIX` | `fdf2:83ec:1caf:1::/64` | Fixed OMR (off-mesh routable) IPv6 prefix of the Thread network, e.g. "fdxx:xxxx:xxxx:1::/64" (random ULA, RFC 4193). Empty = border router picks a random one that changes with every new Thread network. A fixed prefix lets the LAN router keep one static route to the gateway. | `thread-network-init_1.0.bb` |
| `OTBR_CHANNEL` | `20` | Thread channel (11-26) of a new network. An existing network (restored, or joined) keeps the channel of its dataset. Empty = random channel of "dataset init new" | `thread-network-init_1.0.bb` |
| `WMBUSMETERS_MQTT_SERVER` | `localhost` | MQTT broker hostname (or hostname:port) for wmbusmeters (e.g. 192.168.1.10 or 192.168.1.10:1883) | `wmbusmeters_1.18.0.bb` |
| `WMBUSMETERS_DEVICE` | `/dev/wmbus:iu891a:t1` | wM-Bus receiver for wmbusmeters (device:type:link modes, e.g. /dev/wmbus:iu891a:t1) | `wmbusmeters_1.18.0.bb` |
| `ZIGBEE2MQTT_MQTT_SERVER` | `mqtt://localhost` | MQTT broker URL for Zigbee2MQTT (e.g. mqtt://192.168.1.10) | `zigbee2mqtt_2.12.0.bb` |
| `ZIGBEE2MQTT_BASE_TOPIC` | `@GATEWAY_ID@/zigbee` | MQTT base topic of Zigbee2MQTT, unique per broker. @GATEWAY_ID@ = gateway ID from the CM4 serial number (gateway-id) | `zigbee2mqtt_2.12.0.bb` |
| `ZIGBEE2MQTT_DEFAULT_DIR` | `${GATEWAY_SECRETS_DIR}/zigbee2mqtt` | Optional default data of Zigbee2MQTT: configuration.yaml (@ZIGBEE2MQTT_MQTT_SERVER@ / @ZIGBEE2MQTT_BASE_TOPIC@ / @GATEWAY_ID@ are replaced), coordinator_backup.json, database.db, external_converters/ (see os/secrets/README.md). Missing = defaults of the layer | `zigbee2mqtt_2.12.0.bb` |
| `ZIGBEE2MQTT_HA_BRIDGE_NAME` | `IoT-Gateway (Zigbee)` | Name of the Zigbee bridge device in Home Assistant, parent of all Zigbee devices | `zigbee2mqtt_2.12.0.bb` |
| `ZIGBEE2MQTT_CHANNEL` | `25` | Zigbee channel (11-26) of a new network, written once into configuration.yaml (advanced: channel:). An existing network keeps its channel. Empty = Zigbee2MQTT default (11) | `zigbee2mqtt_2.12.0.bb` |
| `ZIGBEE2MQTT_MEMORY_HIGH` | `384M` | systemd MemoryHigh= of Zigbee2MQTT (memory is reclaimed above it) | `zigbee2mqtt_2.12.0.bb` |
| `ZIGBEE2MQTT_MEMORY_MAX` | `512M` | systemd MemoryMax= of Zigbee2MQTT (OOM kill and restart above it) | `zigbee2mqtt_2.12.0.bb` |
| `ZIGBEE2MQTT_NODE_HEAP` | `256` | Node.js heap limit of Zigbee2MQTT in MB (NODE_OPTIONS=--max-old-space-size) | `zigbee2mqtt_2.12.0.bb` |
| `ZIGBEE2MQTT_USB_VID` | `10c4` | USB vendor ID of the Zigbee USB stick (CM4 IO Board dev setup only) | `zigbee2mqtt_2.12.0.bb` |
| `ZIGBEE2MQTT_USB_PID` | `ea60` | USB product ID of the Zigbee USB stick (CM4 IO Board dev setup only) | `zigbee2mqtt_2.12.0.bb` |
| `RAUC_KEY_FILE` | `${GATEWAY_KEYS_DIR}/rauc/development-1.key.pem` | Private key that signs the RAUC bundles | `gateway-os-bundle.bb` |
| `RAUC_CERT_FILE` | `${GATEWAY_KEYS_DIR}/rauc/development-1.cert.pem` | Certificate of the RAUC bundle signing key | `gateway-os-bundle.bb` |
| `GATEWAY_BACKUP_REMOTE` | `` | rsync/ssh destination of the daily backup, e.g. "backup@192.168.1.10:/volume1/backups/gateway/" (empty = no backup) | `gateway-backup_1.0.bb` |
| `GATEWAY_HEALTH_UNITS` | `NetworkManager.service otbr-agent.service gateway-telemetry.service` | Units that must be active on the first boot of a new system, otherwise rollback to the previous slot | `gateway-health-check_1.0.bb` |
| `GATEWAY_HEALTH_DEVICE_UNITS` | `/dev/zigbee:zigbee2mqtt.service /dev/lora:lora-packet-forwarder.service` | "<device>:<unit>" pairs, unit only required while the device exists (USB peripherals) | `gateway-health-check_1.0.bb` |
| `GATEWAY_HEALTH_TIMEOUT` | `300` | Seconds the health check waits for the units before it rolls back | `gateway-health-check_1.0.bb` |
| `GATEWAY_ID_PREFIX` | `iot-gateway` | Prefix of the gateway ID (<prefix>-<CM4 serial number>), used as hostname and e.g. in the Zigbee2MQTT base topic | `gateway-id_1.0.bb` |
| `GATEWAY_IO_MQTT_HOST` | `` | MQTT broker host for the GPIO bridge (empty = same as gateway-telemetry, TELEMETRY_MQTT_HOST) | `gateway-io_1.0.bb` |
| `GATEWAY_IO_DEVICE_NAME` | `IoT-Gateway (I/O)` | Name of the I/O device in Home Assistant (GPIO header) | `gateway-io_1.0.bb` |
| `GATEWAY_IO_GPIO_CONFIG` | `gpio-num0=binary_sensor gpio-num1=binary_sensor gpio-num2=binary_sensor gpio-num3=binary_sensor gpio-num4=binary_sensor gpio-num5=binary_sensor gpio-num6=binary_sensor gpio-num7=binary_sensor` | GPIO header lines as Home Assistant entities, "<line>=switch|binary_sensor|off[,inverted][,on]" space separated (empty = none) | `gateway-io_1.0.bb` |
| `GATEWAY_MQTT_LOGIN_FILE` | `${GATEWAY_SECRETS_DIR}/mqtt.conf` | MQTT broker login of all services (GATEWAY_MQTT_USERNAME / GATEWAY_MQTT_PASSWORD, see os/secrets/mqtt.conf.sample). Missing file = anonymous connection | `gateway-mqtt_1.0.bb` |
| `POWER_BATTERY_LEVEL` | `1` | Level of powermux-status (GPIO7) on battery (TPS2121 ST: 1 = battery, 0 = mains) | `gateway-power-monitor_1.0.bb` |
| `POWER_SHUTDOWN_PERCENT` | `10` | Clean shutdown when the gateway runs on battery and the battery is at or below this charge in % | `gateway-power-monitor_1.0.bb` |
| `POWER_SHUTDOWN_DELAY` | `5` | Ride-through time for mains dropouts: clean shutdown after this many seconds on battery (0 = only at POWER_SHUTDOWN_PERCENT) | `gateway-power-monitor_1.0.bb` |
| `POWER_MODULE_SERVICES` | `zigbee2mqtt.service otbr-agent.service wmbusmeters.service` | Services of the radio modules, stopped on battery and started again when mains returns in time | `gateway-power-monitor_1.0.bb` |
| `POWER_USB_PORT` | `/sys/bus/usb/devices/${GATEWAY_USB_HUB}:1.0/${GATEWAY_USB_HUB}-port2/disable` | sysfs attribute that switches the USB-A port X1701 off on battery (port 2 of the hub, empty = never) | `gateway-power-monitor_1.0.bb` |
| `GATEWAY_RS485_PRODUCT` | `IoT-Gateway RS485` | USB product string written to the EEPROM of the FT230X (RS485 port), matched by the udev rule for /dev/rs485 | `gateway-rs485_1.0.bb` |
| `GATEWAY_RS485_MANUFACTURER` | `Kampis Elektroecke` | USB manufacturer string written to the EEPROM of the FT230X (RS485 port) | `gateway-rs485_1.0.bb` |
| `GATEWAY_RS485_USB_PATH` | `${GATEWAY_USB_HUB}.1` | sysfs name of the USB device of the RS485 FT230X (empty = never program an EEPROM) | `gateway-rs485_1.0.bb` |
| `TELEMETRY_MQTT_HOST` | `localhost` | MQTT broker host for the gateway telemetry (Home Assistant device "IoT-Gateway") | `gateway-telemetry_1.0.bb` |
| `TELEMETRY_DEVICE_NAME` | `IoT-Gateway` | Name of the gateway device in Home Assistant (CPU, memory, disk, battery, uptime) | `gateway-telemetry_1.0.bb` |
| `TELEMETRY_LORA_DEVICE_NAME` | `IoT-Gateway (LoRa)` | Name of the LoRa gateway device in Home Assistant, parent of all LoRa sensors | `gateway-telemetry_1.0.bb` |
| `TELEMETRY_BLE_DEVICE_NAME` | `IoT-Gateway (Bluetooth)` | Name of the Bluetooth gateway device in Home Assistant, parent of all BLE sensors | `gateway-telemetry_1.0.bb` |
| `TELEMETRY_WMBUS_DEVICE_NAME` | `IoT-Gateway (wM-Bus)` | Name of the wM-Bus gateway device in Home Assistant (wmbusmeters status and version) | `gateway-telemetry_1.0.bb` |
| `GATEWAY_UPDATE_SERVER` | `` | Update server (base URL, e.g. http://192.168.0.1), bundle expected at <server>/bundles/gateway-os-bundle-<MACHINE>.raucb; GATEWAY_UPDATE_URL overrides the full URL (both empty = no update entity) | `gateway-telemetry_1.0.bb` |
| `GATEWAY_UPDATE_CHECK_INTERVAL` | `3600` | Seconds between checks for a new bundle on the update server | `gateway-telemetry_1.0.bb` |
| `GATEWAY_UPDATE_REBOOT` | `1` | Reboot into the new system after an install from Home Assistant (1/0) | `gateway-telemetry_1.0.bb` |
| `RAUC_KEYRING_FILE_PATH` | `${GATEWAY_KEYS_DIR}/rauc/ca.cert.pem` | RAUC keyring (CA certificate) installed on the gateway | `rauc-conf.bbappend` |

<!-- USER_CONFIG_END -->

The table is generated: run `python3 scripts/update-vars-doc.py` after adding
a `# @USER_CONFIG: <description>` line directly above a `VAR ?= "default"`.

---

## Board variants

`GATEWAY_BOARD` adds the override `board-<name>`: recipes use
`VAR:board-cm4io = ...`, and files in `files/board-cm4io/` replace the
default ones.

| | `mainboard` (default) | `cm4io` (dev setup) |
| --- | --- | --- |
| Hardware | IoT-Gateway PCB rev 2.0.0 (`gateway/`) | Raspberry Pi CM4 IO Board + dev kits / USB sticks |
| Module reset/boot GPIOs | `module-reset@<module>.service` releases LoRa, ESP32-C3, Zigbee, Thread and wM-Bus from reset ([Module reset](#module-reset)) | no-op unit (dev kits and USB sticks have their own reset) |
| `eth0` (Ethernet) | DHCP plus static `192.168.0.2/24` | static `192.168.0.2/24` only, point-to-point link to the build host or flashing station, no default route |
| LoRa | RAK5146 USB concentrator (`0483:5740`) on hub port 3, `/dev/lora`, reset `lora-reset` | RAK5146 USB concentrator on a USB port of the IO Board |
| Zigbee | CC2652P module on UART4, `/dev/zigbee` | USB stick, `/dev/zigbee` by VID/PID (`ZIGBEE2MQTT_USB_VID`/`_PID`, default `10c4:ea60`). `zigbee2mqtt` starts when it is plugged in, skipped without it |
| Thread RCP | Fanstel BT40 (nRF5340) on UART2, `/dev/thread` | nRF5340-DK on UART2 (40-pin header pin 27 TxD / 28 RxD), `/dev/thread` |
| wM-Bus | iM891A-XL on UART5, `/dev/wmbus` | none, wmbusmeters disabled |
| RS485 | FT230XQ on hub port 1, `/dev/rs485` | none |
| ESP-NOW | ESP32-C3 on hub port 4, `/dev/espnow` | ESP32-C3 on any USB port, `/dev/espnow` |
| Power monitor, power source, GPIO header | yes | none (no power muxes, no expander) |
| Debug console | mini UART (`ttyS0`, GPIO14/15), header X903 | mini UART (`ttyS0`), 40-pin header pins 8/10 |

The services always use the same device names (`/dev/thread`,
`/dev/zigbee`, `/dev/lora`, `/dev/wmbus`, `/dev/rs485`, `/dev/espnow`); only the udev rules
differ per board. Both boards use the same devicetree.

The nRF5340-DK's J-Link drives P1.00 through its virtual COM port, which
blocks the RCP's RxD. Disable it once with J-Link Commander (`vcom disable`)
and power-cycle the DK.

---

## Hardware

Raspberry Pi CM4 (BCM2711, Cortex-A72 quad-core, aarch64) with wireless
(CYW43455: Wi-Fi `brcmfmac`, Bluetooth on UART0). Boot chain: EEPROM
bootloader → firmware (`start4.elf`, `config.txt` on `BOOT`) → U-Boot
(`RPI_USE_U_BOOT`) → boot script (A/B slot) → kernel and devicetree from the
rootfs slot.

- **Devicetree:** `recipes-kernel/linux/linux-raspberrypi/iot-gateway-cm4.dts`
  (includes `bcm2711-rpi-cm4.dts`, built in the kernel tree as
  `broadcom/iot-gateway-cm4.dtb`): UARTs, I2C devices, `dwc2` in host mode,
  PCB antenna of the CM4 (ANT1, U.FL not used), `gpio-line-names` for every signal, HDMI / audio /
  SPI / unused I2C disabled. No `config.txt` overlays.
- **Kernel fragments** (`linux-raspberrypi_%.bbappend`): `peripherals.cfg`
  (I2C, PCF857x, MAX17048, INA219, PCF85063, ATECC, FTDI / CP210x / ACM),
  `usb-classes.cfg` (USB device classes, [USB](#usb)), `wireless.cfg` (brcmfmac, Bluetooth over serdev), `rauc.cfg`, `system.cfg`
  (watchdog, NVMe), `no-can.cfg` (CAN removed).
- **Firmware:** `linux-firmware-rpidistro-bcm43455`,
  `bluez-firmware-rpidistro-bcm4345c0-hcd` (`synaptics-killswitch` license
  accepted in the distro). `brcmfmac` loads
  `brcm/brcmfmac43455-sdio.<first devicetree compatible>.bin`: for
  `kampis-elektroecke,iot-gateway-cm4` the bbappend
  `recipes-kernel/linux-firmware-rpidistro/` adds links to the files of
  `raspberrypi,4-compute-module` (`GATEWAY_DT_COMPATIBLE`). Without them there
  is no `wlan0`.
- **Bluetooth:** kernel serdev driver (`hci_uart_bcm`) only.
  `recipes-connectivity/bluez5/bluez5_%.bbappend` removes `pi-bluetooth`
  (`hciuart.service`), which meta-raspberrypi adds to `bluez5`: it would open
  the same UART again and fail.
- **Bootloader EEPROM:** `os/scripts/cm4/boot.conf`, written by `flash-cm4`.
  `rpi-eeprom` is installed for `rpi-eeprom-config` (read only; the EEPROM is
  not updated in the field).

### Pin assignment

The GPIO bank runs at 3.3 V. Pin assignment from issue #41 / #42. The
services only use the `gpio-line-names` labels (libgpiod 2: `gpioget
<name>`, `gpioset <name>=1`), never chip and offset.

| BCM GPIO | Signal | Line name / peripheral | Direction, default |
| --- | --- | --- | --- |
| 0 / 1 / 2 / 3 | Thread nRF5340 TxD / RxD / CTS / RTS | `uart2` | |
| 4 | Battery-Wake | `battery-wake` | out, external pull-down, 100 ms pulse at start |
| 5 / 6 | Thread.Reset / Thread.Boot | `thread-reset` / `thread-boot` | out, external pull-up |
| 7 | PowerMux-Status | `powermux-status` | in, pull-up (1 = battery) |
| 8 / 9 | Zigbee CC2652P TxD / RxD | `uart4` | |
| 10 | Battery-Backup-Enable | `battery-backup-enable` | out, held high by the kernel (gpio-hog) |
| 11 | wM-Bus.Reset | `wmbus-reset` | out, external pull-up |
| 12 / 13 | wM-Bus iM891A-XL TxD / RxD | `uart5` | |
| 14 / 15 | debug console, header X903 | `uart1` (mini UART, `ttyS0`) | |
| 16 | ESP-Enable (ESP32-C3) | `esp-enable` | out |
| 17 | ~Battery-Alert | `battery-alert` | in, pull-up (also in `config.txt`) |
| 18 / 23 | free | | |
| 19 / 24 | Zigbee.Reset / Zigbee.Boot | `zigbee-reset` / `zigbee-boot` | out, external pull-up |
| 20 | AT-DET (PoE) | `at-det` | in, pull-up |
| 21 | Input-Status | `input-status` | in, pull-up (1 = DC jack, 0 = PoE) |
| 22 | Battery-Charge-Enable (~EN of the BQ25300) | `battery-charge-enable` | out, external pull-down (charging) |
| 25 | LoRa-Reset | `lora-reset` | out, external pull-up (runs) |
| 26 | SSD-Power-Enable | `ssd-power-enable` | out, held high by the kernel (gpio-hog) |
| 27 | ~Battery-Charge | `battery-charge` | in, pull-up (also in `config.txt`), 0 = charging |
| 30 - 33 | Bluetooth (on the module): CTS0, RTS0, TxD0, RxD0 | `uart0` | ALT3, pinmux in the devicetree (`gateway_uart0_bt_pins`) |
| 44 / 45 | I2C SDA0 / SCL0 | `i2c0if` → `/dev/i2c-0` | |

I2C (`/dev/i2c-0`, 100 kHz, GPIO44/45 directly on `i2c0if`: the `i2c0mux`
would remux GPIO0/1 of the Thread UART):

| Address | Device | Driver / use |
| --- | --- | --- |
| `0x36` | MAX17048 fuel gauge (IC803) | `max17040_battery`, `/sys/class/power_supply/max17040-0/` |
| `0x38` | PCF8574A IC1404, GPIO header X1402 | `gpio-pcf857x`, lines `gpio-num0..7` |
| `0x40` | INA219 (IC603), shunt R607 10 mΩ | `ina2xx`, hwmon `ina219` |
| `0x51` | PCF85063 RTC (IC1402) | `rtc-pcf85063`, `/dev/rtc0` |
| `0x60` | ATECC608B (IC1401) | no kernel driver, `cryptoauthlib` over `/dev/i2c-0` |

The PCF8574A has no `INT` output connected: the kernel offers no edge
events for its lines, `gateway-io` polls the header inputs.

### UARTs

| CM4 UART | Linux | GPIO TxD / RxD (RTS / CTS) | `mainboard` | `cm4io` |
| --- | --- | --- | --- | --- |
| UART0 (PL011) | `ttyAMA0`, `serdev` | 32 / 33 (31 / 30) | Bluetooth (CYW43455, `hci0`) | Bluetooth |
| mini UART | `ttyS0` | 14 / 15 | **Debug console** X903, 115200 8N1, 3.3 V (`SERIAL_CONSOLES`) | 40-pin header 8 / 10 |
| UART2 (PL011, `fe201400`) | `ttyAMA*` → `/dev/thread` | 0 / 1 (3 / 2) | **Thread RCP** nRF5340, 115200, RTS/CTS routed (not used by the RCP yet) | nRF5340-DK, header 27 / 28 |
| UART4 (PL011, `fe201800`) | `ttyAMA*` → `/dev/zigbee` | 8 / 9 | **Zigbee** CC2652P, 115200 | unused (Zigbee is a USB stick) |
| UART5 (PL011, `fe201a00`) | `ttyAMA*` → `/dev/wmbus` | 12 / 13 | **wM-Bus** iM891A-XL | unused |

The `ttyAMA` numbers depend on the probe order: the udev rules match the
controller address (`KERNELS=="fe201400.serial"`), so the services see fixed
names. UART3 is disabled. The issue lists "UART3-5"; the pin assignment in
#41 uses UART2/4/5, which is what the devicetree follows.

### Module reset

All radio modules run from the global 3.3 V rail: there are no per-module
power switches on rev 2.0.0, a module is stopped by holding it in reset.
The reset (and boot) lines have external 10k pull-ups to +3.3 V: a released
line is high and the module runs (also before Linux boots). Only an active
low keeps a module in reset.

| Module | Reset | Boot (bootloader) | Unit | Pulled in by |
| --- | --- | --- | --- | --- |
| LoRa (RAK5146, USB hub port 3) | GPIO25 `lora-reset` | – | `module-reset@lora` | `multi-user.target` at boot; `lora-packet-forwarder` starts when the concentrator enumerates (udev) |
| ESP32-C3 (USB hub port 4) | GPIO16 `esp-enable` | – | `module-reset@esp` | `multi-user.target` at boot |
| Zigbee (CC2652P) | GPIO19 `zigbee-reset` | GPIO24 `zigbee-boot` (BSL) | `module-reset@zigbee` | `zigbee2mqtt.service` (`Requires=`) |
| Thread (nRF5340, Fanstel BT40) | GPIO5 `thread-reset` | GPIO6 `thread-boot` (MCUboot serial recovery) | `module-reset@thread` | `otbr-agent.service` (drop-in `10-module-reset.conf`) |
| wM-Bus (iM891A-XL) | GPIO11 `wmbus-reset` | – | `module-reset@wmbus` | `wmbusmeters.service` (`Requires=`) |

`module-reset@<module>.service` (`gateway-module-reset`) gives the module a
reset pulse (`MODULE_RESET_PULSE`, 0.1 s), then holds reset and boot high
(`gpioset`) while it runs. The lines are listed in `/etc/default/module-reset`.
`StopWhenUnneeded=yes`: when the module's service stops, the lines are
released (the module keeps running, unused); the next start resets it. `module-reset hold <module>|all` keeps modules in reset (used by
`gateway-power-monitor` on battery). `flash-nrf5340` and `flash-cc2652p`
drive the boot / reset lines themselves to enter the bootloaders.

Check: `systemctl status module-reset@thread`, `gpioinfo | grep -E
"reset|boot|enable"` (consumer `module-<module>`).

On the CM4 IO Board `module-reset@.service` is a no-op unit
(`files/board-cm4io/`).

### Battery and sensors

The battery only bridges short mains dropouts and gives the gateway time for
a clean shutdown (MQTT offline status included), it does not run the
gateway: the boost converter delivers about 2 A, enough for the CM4, not for
all loads.

| Signal / device | Function |
| --- | --- |
| `battery-backup-enable` (GPIO10) | ON of the load switch IC802 between cell and boost converter. Held high by the kernel (gpio-hog) from the GPIO probe until the halt. `poweroff` switches the PMIC of the CM4 off (`POWER_OFF_ON_HALT=1`), the external pull-down R807 opens IC802: a gateway on battery really switches off |
| `battery-wake` (GPIO4) | 100 ms pulse when `gateway-power-monitor` starts: switches on the BQ29704 protection after a cell was connected (issue #12). Must not stay on (raises the overcurrent threshold) |
| `battery-charge-enable` (GPIO22) | ~EN of the BQ25300 charger: the external pull-down R801 keeps charging on |
| `battery-charge` (GPIO27), `battery-alert` (GPIO17) | charger status / MAX17048 alert (inputs, active low) |
| MAX17048 (`0x36`) | state of charge, `/sys/class/power_supply/max17040-0/{capacity,voltage_now}` |
| INA219 (`0x40`) | input of the board after the power mux IC602 = `V_In`: hwmon `ina219`, `in1_input` mV, `curr1_input` mA, `power1_input` µW (shunt 10 mΩ). Home Assistant "Supply Voltage/Current/Power" |
| CPU temperature | `/sys/class/thermal/thermal_zone0/temp` (BCM2711), "CPU Temperature" |

There is no ADC on rev 2.0.0: `V_In` comes from the INA219.

**Power source (mainboard):** two TPS2121 power muxes:

| Mux | IN1 / IN2 | Line | Level |
| --- | --- | --- | --- |
| IC602 | DC jack / PoE | GPIO21 `input-status` | **1 = DC, 0 = PoE** (not inverted) |
| IC703 | mains (LM62460 buck) / battery (ADP1614 boost) | GPIO7 `powermux-status` | **0 = mains, 1 = battery** (`POWER_BATTERY_LEVEL`) |

Home Assistant sensor "Power Source": `DC` / `PoE` / `Battery`
(`TELEMETRY_POWER_SOURCE_LINES`).

`gateway-power-monitor` (mainboard only):

- **On battery** (debounced, polled every second): switches the USB-A port
  X1701 off (`POWER_USB_PORT`, [USB](#usb)), stops the services of the
  radio modules (`POWER_MODULE_SERVICES`) and holds LoRa, ESP32-C3, Zigbee,
  Thread and wM-Bus in reset at once (`module-reset hold all`), sends the
  Home Assistant event `on_battery`.
- **Ride-through:** mains back within `POWER_SHUTDOWN_DELAY` seconds (default
  5): the modules are released, their services started again and the USB-A
  port is switched on
  (`mains_restored`).
- **Otherwise:** publishes the event `shutdown` and a retained `offline` on
  `POWER_OFFLINE_TOPICS` (the availability topics of `gateway-telemetry` and
  `gateway-io`: a clean MQTT disconnect does not trigger the broker's last
  will), then `systemctl poweroff`. Also at `POWER_SHUTDOWN_PERCENT`
  (default 10 %) regardless of the delay. Works without MQTT.
- Writes the source to `/run/gateway-power/state`, Home Assistant binary
  sensor "Mains Power".

Size the ride-through with the measured shutdown time: delay + shutdown must
fit into the hold-up energy of the cell (to be measured on the hardware).

**Hardware version:** rev 2.0.0 has no board revision straps. The revision
shown as "Hardware" in Home Assistant comes from the devicetree, property
`kampis-elektroecke,hw-revision` of the root node (`2.0.0`,
`/proc/device-tree/kampis-elektroecke,hw-revision`). The CM4 IO Board uses
the same devicetree and shows the same revision.

### Ready LED and power button

- **Ready LED (LED901)** on `LED_nACT` of the CM4, Linux LED
  `/sys/class/leds/ACT`. `gateway-ready-led.service` switches it on after
  `multi-user.target` and off when the shutdown starts. The eMMC trigger is
  disabled in the devicetree and in `config.txt`. The firmware still uses the
  LED for its error patterns during boot.
- **Power button (SW901)** pulls `GLOBAL_EN` of the CM4 low: it **cuts the
  power at once, without a shutdown**, and the OS cannot read it. Shut down
  through the software first (`poweroff`), then press SW901 to start the CM4
  again.

A hard power cut is survivable: the rootfs is mounted read-only, `DATA` is
ext4 with a journal. Data written in the last seconds can be lost. `BOOT` is
FAT and holds the U-Boot environment, which is written at every boot (boot
counter) and by RAUC: do not press SW901 during the boot or an update.

### USB

The USB 2.0 port of the CM4 (`dwc2`, host only) goes to the hub IC1701
(`GATEWAY_USB_HUB`, sysfs `1-1`):

| Port | Device | Name |
| --- | --- | --- |
| 1 | RS485, FT230XQ | `/dev/rs485` |
| 2 | USB-A port X1701 (0.5 A) | - |
| 3 | LoRa, RAK5146 | `/dev/lora` |
| 4 | ESP32-C3 | `/dev/espnow` |

The udev rules of the on-board devices match the hub port as well as the USB
ID: an FTDI adapter or an ESP32 on X1701 never takes over their names.

**USB-A port X1701:** USB serial adapters (ACM, FTDI, CP210x, CH341, PL2303)
and storage work. The kernel has no drivers for keyboards, network adapters,
printers and audio (`usb-classes.cfg`); this also applies to the USB ports of
the CM4 IO Board.

**USB sticks** (FAT, exFAT, NTFS, ext4) appear as `/run/media/<device>`, e.g.
`/run/media/sda1` (`gateway-usb-storage`). They are mounted on the first
access and unmounted after 5 s without one, so a stick can be pulled out when
nothing uses it. Programs on a stick cannot be executed (`noexec`).

VBUS of X1701 is the port power of hub port 2,
`gateway-power-monitor` switches it off on battery. By hand:

```bash
echo 1 > /sys/bus/usb/devices/1-1:1.0/1-1-port2/disable   # off, 0 = on
```

An overcurrent of the port is not reported.

### RS485

FT230XQ (IC1403, USB hub port 1) with a THVD1400 transceiver (issue #38).
`CBUS0` of the FT230X drives `DE` / `~RE`: it must be `TXDEN` in the EEPROM
of the FT230X, then the driver is switched in hardware for exactly the frame
and `ftdi_sio` needs no RS485 settings.

`gateway-rs485`:

- `rs485-provision@<usb device>.service`, started by udev when the FT230X
  on `GATEWAY_RS485_USB_PATH` (default: port 1 of the hub, `1-1.1`) appears: reads the EEPROM
  back with `ftdi_eeprom` (libftdi) and only writes it when `CBUS0` or the
  product string differ (limited MTP write cycles): `CBUS0 = TXDEN`,
  `CBUS1..3 = TRISTATE`, manufacturer / product `IoT-Gateway RS485`
  (`GATEWAY_RS485_PRODUCT`), serial `RS485-<gateway serial>`, self powered.
  Then the device re-enumerates. FT230X adapters on other USB ports are
  never touched. Force a rewrite: `FORCE=1 /usr/libexec/gateway-os/rs485-provision`.
- udev rule: `/dev/rs485` for the FT230X with the product string on that port.

To do on the hardware: check `GATEWAY_RS485_USB_PATH` (`ls
/sys/bus/usb/devices/`), Modbus RTU loopback at 9600 / 115200 baud, `DE`
over the whole frame (oscilloscope).

---

## Protocol Stack

The services only use the device names below. Which hardware sits behind
them per board: see [Board variants](#board-variants).

### LoRaWAN

- **Hardware / device:** RAK5146 USB concentrator (SX1302), `/dev/lora`
- **Reset (mainboard):** `module-reset@lora` releases the RAK5146 from reset
  (`lora-reset`) at boot, then it enumerates on USB ([Module reset](#module-reset))
- **Services:** `lora-packet-forwarder` (`/opt/lora-packet-forwarder/`, EU868)
  → `chirpstack-gateway-bridge` → MQTT
- Started by udev when the concentrator appears, stopped when it disappears.
  `gateway-telemetry` restarts the forwarder if the bridge stops publishing
  stats (`LORA_WATCHDOG_TIMEOUT`)

![Device page of the LoRa gateway in Home Assistant](../../../docs/images/home-assistant/lora.png)

### Zigbee

- **Device:** `/dev/zigbee`, adapter `zstack` (EFR32 sticks such as the
  ZBDongle-E: `ember`)
- **Reset (mainboard):** `module-reset@zigbee` releases the CC2652P from
  reset (`zigbee-reset`, `zigbee-boot` high = normal boot) before
  `zigbee2mqtt` starts ([Module reset](#module-reset))
- **Service:** `zigbee2mqtt`, data in `/var/lib/zigbee2mqtt/`. On the CM4 IO
  Board started when the USB stick is plugged in
- **Default data:** `recipes-connectivity/zigbee2mqtt/files/configuration.yaml`,
  or your own in `os/secrets/zigbee2mqtt/` (ignored by git,
  `ZIGBEE2MQTT_DEFAULT_DIR`): `configuration.yaml` (template
  `configuration.yaml.sample`), `coordinator_backup.json` and `database.db`
  to move an existing network with its devices, `external_converters/` (e.g.
  BeeLight). Only a new gateway gets them: existing data on DATA stay
  ([os/secrets/README.md](../../secrets/README.md))
- **Discovery watchdog** (`gateway-telemetry`, #42): Zigbee2MQTT publishes its
  Home Assistant discovery configs only when it starts, not when it reconnects.
  A broker without persistence loses them at a restart, Home Assistant loses
  all Zigbee devices and Zigbee2MQTT stays `online`. `gateway-telemetry`
  watches the retained configs with `<base topic>/bridge/state` as
  availability topic and restarts `zigbee2mqtt` when none of them has been on
  the broker for `ZIGBEE_WATCHDOG_TIMEOUT` seconds while it is online (default
  90, `/etc/default/gateway-telemetry`, 0 = off), at most every 15 min. Off while the Home
  Assistant integration of Zigbee2MQTT is disabled. The broker should still
  run with persistence (Mosquitto: `persistence true`)
- **Memory:** `MemoryHigh=384M` / `MemoryMax=512M`, Node.js heap
  `--max-old-space-size=256` (`ZIGBEE2MQTT_MEMORY_HIGH`, `_MEMORY_MAX`,
  `_NODE_HEAP`), see [System](#system)
- **Base topic:** `<gateway ID>/zigbee`, e.g. `iot-gateway-a1b2c3d4/zigbee`
  (`ZIGBEE2MQTT_BASE_TOPIC`, default `@GATEWAY_ID@/zigbee`). Two Zigbee2MQTT
  instances with the same base topic on one broker delete each other's Home
  Assistant entities, the gateway ID keeps it unique without per-gateway
  settings. `zigbee2mqtt.service` fills in `@GATEWAY_ID@` at the first start
  (`/var/lib/zigbee2mqtt/configuration.yaml`)
- **Gateway ID:** `gateway-id.service` writes `/run/gateway-id.env` at boot:
  `GATEWAY_SERIAL` (last 8 hex digits of the CM4 serial number, put into the
  devicetree by the boot script, fallback `/proc/cpuinfo`, `/etc/machine-id`) and `GATEWAY_ID=<GATEWAY_ID_PREFIX>-<serial>`.
  Services load it with `EnvironmentFile=/run/gateway-id.env`. It is also
  the hostname (`iot-gateway-a1b2c3d4.local` via mDNS), as long as
  `/etc/hostname` still has the image default `iot-gateway`

**Coordinator firmware** (`cc2652p-firmware`): Z-Stack 3.x coordinator of
Koenkk (launchpad build `CC1352P2_CC2652P_launchpad`, UART on DIO12/13,
bootloader backdoor on DIO15 active low, like the RF-BM-2652 on the
mainboard and the Sonoff ZBDongle-P), installed as
`/usr/share/cc2652p/CC2652P_coordinator.hex`.

`flash-cc2652p [image]` stops `zigbee2mqtt`, enters the ROM bootloader of the
CC2652P, erases, writes and verifies the image with `cc2538-bsl` over
`/dev/zigbee` (`CC2652P_BSL_BAUD`, default 500000, auto baud) and starts
`zigbee2mqtt` again:

- **mainboard:** bootloader via `zigbee-boot` (GPIO24 → DIO15) low during a
  reset pulse on `zigbee-reset` (GPIO19), no interaction
- **cm4io:** Sonoff USB stick, bootloader via DTR/RTS of its USB-UART
  (`--bootloader-sonoff-usb`)

The mass erase clears the network in the coordinator's NV memory:
Zigbee2MQTT restores it from `/var/lib/zigbee2mqtt/coordinator_backup.json`
at the next start, the devices stay paired (back up `/var/lib/zigbee2mqtt`
first). A new image must keep the bootloader backdoor on DIO15 in its CCFG,
otherwise the next update needs JTAG.

![Device page of the Zigbee bridge in Home Assistant](../../../docs/images/home-assistant/zigbee.png)

### Wireless M-Bus

- **Device:** `/dev/wmbus` (iM891A-XL, mainboard only), `iu891a:t1` at 115200 baud (`WMBUSMETERS_DEVICE`)
- **Reset (mainboard):** `module-reset@wmbus` releases the iM891A-XL from reset
  (`wmbus-reset`) before `wmbusmeters` starts ([Module reset](#module-reset))
- **Service:** `wmbusmeters`, config in `/etc/wmbusmeters.d/`, log in
  `/var/log/wmbusmeters/`

### Bluetooth LE

- **Hardware:** CYW43455 of the CM4, Bluetooth on UART0 with RTS/CTS
  (GPIO30-33, `hci_uart_bcm` over serdev, `hci0`, BD address from the
  firmware devicetree, copied by the boot script). No `pi-bluetooth` /
  `hciuart`
- **Service:** `theengs-gateway` 1.8.0 (Theengs Decoder 2.5.0) decodes BLE
  sensor advertisements, MQTT topics `home/TheengsGateway/BTtoMQTT/<MAC>`
- **Home Assistant:** every sensor is a device of its own under
  `IoT-Gateway (Bluetooth)`. iBeacons are filtered out
- **Memory:** `MemoryHigh=160M` / `MemoryMax=256M` (`THEENGS_MEMORY_HIGH`,
  `_MEMORY_MAX`)
- Python dependencies missing in scarthgap: `recipes-devtools/python/`
- Test firmware: `firmware/device/ESP32_BLE` (BTHome v2)

![Device page of the Bluetooth gateway in Home Assistant, without the received sensors](../../../docs/images/home-assistant/bluetooth.png)

### ESP-NOW

The ESP32-C3 (hub port 4, `/dev/espnow`) receives and sends ESP-NOW frames,
`espnow2mqtt` (`gateway-espnow`) connects it to MQTT. Started by udev when the
ESP32-C3 appears. `<mac>` = 12 lower case hex digits:

| Topic (below `ESPNOW_BASE_TOPIC`, default `espnow`) | Content |
| --- | --- |
| `<mac>/rx` | received frame: `{"payload": "<hex>", "text": "...", "rssi": -61, "channel": 1, "dst": "ffffffffffff", "broadcast": true}`, `text` only for printable UTF-8 |
| `<mac>/tx` | send a frame: `{"payload": "<hex>"}` or `{"text": "..."}`, `ffffffffffff` = broadcast |
| `<mac>/tx/result` | `{"status": "ok"}` or `{"status": "error", "error": "not acknowledged"}` |
| `bridge/state`, `bridge/info` | `online` / `offline`, firmware, MAC, channel, peers, lost frames (retained) |
| `bridge/channel/set` | channel, until the next restart of the service |
| `bridge/peer/add`, `bridge/peer/remove` | MAC address |

- **Channel:** all ESP-NOW devices must use the **same Wi-Fi channel** as the
  ESP32-C3 (`ESPNOW_CHANNEL`, default 1). A device that is also connected to
  a Wi-Fi network always uses the channel of its access point: then
  `ESPNOW_CHANNEL` must be that channel. See [Radio channels](#radio-channels).
- **Peers:** a destination is added to the peer list with its first frame. The
  ESP32-C3 has room for 20, the oldest one is replaced. `ESPNOW_PEERS` are
  always kept. Receiving needs no entry.
- Frames are not encrypted. Up to 250 bytes (ESP-NOW v1) or 1470 bytes (v2).
- **Home Assistant** (MQTT discovery, `ESPNOW_HA_DISCOVERY`, default on): device
  "IoT-Gateway (ESP-NOW)" (`ESPNOW_DEVICE_NAME`, connected via the gateway
  device) with connection state, channel and dropped frames (counted by the
  ESP32-C3 since its start, also while no bridge reads the port). Every sender
  becomes a device `ESP-NOW <mac>` below it at its first frame: RSSI, last
  seen and one sensor per number of a JSON object payload, e.g.
  `{"temperature": 21.5, "humidity": 48}` (°C, %, hPa, V, ... by field name,
  `id` / `seq` are skipped). New fields add sensors. A sender that is gone
  stays until it is deleted in Home Assistant.
- **Firmware:** `flash-espnow [image]` stops the service, writes the firmware
  of the image (`/usr/share/espnow/espnow-bridge.bin`) with `esptool` over USB
  and starts the service again. **A new ESP32-C3 is empty: run it once.** If a
  broken firmware disabled the USB port, close JP1801 and run `systemctl
  restart module-reset@esp` first. Source and protocol: `firmware/ESP32-C3`.

![Device page of the ESP-NOW bridge in Home Assistant](../../../docs/images/home-assistant/espnow.png)

### Thread

- **Hardware / device:** nRF5340 RCP (`firmware/nRF5340`), `/dev/thread`,
  Spinel/HDLC, 115200 baud
- **Reset (mainboard):** `module-reset@thread` releases the nRF5340 from
  reset (`thread-reset`, `thread-boot` high = no serial recovery) before
  `otbr-agent` starts ([Module reset](#module-reset))
- **Border router:** `otbr-agent`, ot-br-posix `thread-reference-20250612`
  (announces the Thread role via mDNS, last version with Avahi support),
  `wpan0`, backbone `wlan0` with IPv6 (`OTBR_INFRA_IFACE`), TREL enabled,
  IPv6 forwarding on
- **Network start:** `thread-network-init` attaches the network on every
  `otbr-agent` start, sets the fixed OMR prefix and keeps a copy of the
  dataset in `/var/lib/gateway-os/thread-dataset.hex`. A missing dataset is
  restored from it; a new network is only formed on the very first start

```text
OTBR_AGENT_OPTS="-I wpan0 -B wlan0 spinel+hdlc+uart:///dev/thread?uart-baudrate=115200 trel://wlan0"
```

**RCP firmware** (`nrf5340-rcp-firmware`): built from `firmware/nRF5340`
with the nRF Connect SDK of `app/west.yml` (fetched once into `downloads/`
by `do_fetch_ncs`, with the Zephyr SDK ARM toolchain and a Python venv, no
local NCS needed), variant `dk` on the CM4 IO Board, `gateway` on the mainboard. Signed
with `NRF5340_DFU_KEY` (debug key `os/keys/nrf5340/dfu_signing_key.pem`).

| File on the gateway (`/usr/share/nrf5340-rcp/`) | Use |
| --- | --- |
| `rcp.signed.bin` | update over UART: `flash-nrf5340` |
| `netcore-merged.hex` | MCUboot + RCP for a full flash over SWD (first flash, new key) |
| `appcore-merged.hex` | nRF5340-DK only: app-core companion (releases the network core), SWD |

The same files are in `deploy/images/raspberrypi4-64/nrf5340-rcp/` for
flashing from a PC (`nrfjprog --program <file> --chiperase --verify`, net
core: `--coprocessor CP_NETWORK`).

`flash-nrf5340 [image]` stops `otbr-agent`, brings MCUboot into serial
recovery and uploads the image with `mcumgr` over `/dev/thread`, then starts
`otbr-agent` again:

- **mainboard:** recovery via the `thread-boot` / `thread-reset` GPIOs, no
  interaction
- **cm4io:** connect P1.15 of the nRF5340-DK to GND and press RESET on the
  DK when asked (115200 baud)

MCUboot only accepts images signed with its own key: a nRF5340 flashed with
another key (e.g. the old `app/dfu_signing_key.pem`) needs one full flash of
`netcore-merged.hex` (and on the DK `appcore-merged.hex`) over SWD first.

#### LAN route to the Thread network

Thread devices get addresses from the OMR prefix. Not every LAN host learns
the route from the gateway's Router Advertisements (Android does, Synology
DSM does not), so the LAN router needs one static IPv6 route. Both values
are fixed by variables, so the route stays valid when the Thread network is
recreated or the gateway is re-flashed:

| Route field (FritzBox: *Home Network → Network → Network Settings → IPv6 Routes*) | Value | Variable |
| --- | --- | --- |
| IPv6 network / prefix length | `fdf2:83ec:1caf:1::` / `64` | `OTBR_OMR_PREFIX` (`thread-network-init`) |
| Gateway | `fd8f:e72d:8065:0:3f1e:f55:3464:19db` | `OTBR_INFRA_IPV6_ADDRESS` (`ot-br-posix`), set on `wlan0` by a NetworkManager dispatcher script |

`OTBR_INFRA_IPV6_ADDRESS` must lie in the LAN's IPv6 prefix. With several
gateways in one LAN, give each its own OMR prefix and address. Check:
`ot-ctl br omrprefix` (fixed prefix as `Favored`), `ip -6 addr show wlan0`.

### MQTT

No broker on the gateway: all services are clients of an external broker
(`*_MQTT_SERVER` / `*_MQTT_HOST`, see [Configuration Variables](#configuration-variables)).
These are only the defaults of the image: the broker is set for all services
at once on the gateway, see [Broker on the gateway](#broker-on-the-gateway).
`mosquitto-clients` (`mosquitto_pub`) is installed for wmbusmeters and tests.
`gateway-telemetry` publishes gateway status, service states and restart
buttons to Home Assistant via MQTT discovery. Without a network (Wi-Fi not
set up yet) it keeps retrying the broker (5 to 60 s) instead of exiting:

| Home Assistant | Content |
| --- | --- |
| Firmware (device card) | `GatewayOS <DISTRO_VERSION> (<layer git revision>)` |
| Model (device card) | `IoT Gateway (Raspberry Pi CM4)` |
| Hardware (device card) | `Rev. <hw-revision>` from the devicetree (`kampis-elektroecke,hw-revision`) |
| Serial number (device card) | CM4 serial number (`GATEWAY_SERIAL`, gateway-id) |
| Diagnostic entities (one per line; the device card shows no line breaks inside a field) | Linux Kernel, Bootloader (`/proc/device-tree/chosen/u-boot,version`), GatewayOS Layer (`/etc/os-release`: `VERSION_ID` = `DISTRO_VERSION`, `BUILD_ID` = git revision of this layer), Hardware Version |
| Sensors | CPU temperature/load, memory, disk (`DATA` partition), uptime, battery (MAX17048), Supply Voltage/Current/Power (INA219, = `V_In`) |
| eMMC Wear | used eMMC life time in steps of 10 %, upper end of the range (10 = 0-10 %, 110 = exceeded) |
| NVMe Temperature | only with an NVMe SSD |
| Wi-Fi Signal | dBm, unknown while not connected (`WIFI_IFACE` in `/etc/default/gateway-telemetry`, empty = no sensor) |
| Last Backup, Backup | time of the last successful backup; problem if the last run failed or the last success is older than 48 h. Only with `GATEWAY_BACKUP_REMOTE` (see [Backup](#backup)) |
| Power Source | `DC` / `PoE` / `Battery` from the two TPS2121 power muxes (mainboard) |
| Mains Power, Power Event | power source and events of `gateway-power-monitor` (mainboard) |
| GatewayOS (update) | installed / latest version, install button (`GATEWAY_UPDATE_SERVER`, see Updates) |

![Sensors, restart buttons and radio services of the gateway in Home Assistant](../../../docs/images/home-assistant/overview.png)

#### Broker on the gateway

`GATEWAY_MQTT_HOST` / `GATEWAY_MQTT_PORT` in `/etc/default/gateway-mqtt`
replace the broker of every service, no new image needed. Set them on the
[web page](#web-page) or on the command line:

```bash
gateway-config set-mqtt 192.168.1.10 --username gateway   # asks for the password
gateway-config show
```

`gateway-config` checks the values, replaces the whole file (without
`--username`: anonymous connection) and restarts the services. Empty
`GATEWAY_MQTT_HOST` (default) = every service uses its build setting.

- An explicit `IO_MQTT_HOST` (`/etc/default/gateway-io`) or `ESPNOW_MQTT_HOST`
  (`/etc/default/espnow2mqtt`) still wins, `MQTT_HOST` in
  `/etc/default/gateway-telemetry` does not.
- `/etc/wmbusmeters.conf` that was changed on the gateway with an older image
  still has the broker in `shell=` (`mosquitto_pub -L mqtt://...`), which
  wins. Replace `-L "mqtt://<broker>/wmbusmeters/$METER_NAME"` by
  `-t "wmbusmeters/$METER_NAME"` once.
- Zigbee2MQTT and Theengs Gateway save the address in their own
  configuration. After emptying `GATEWAY_MQTT_HOST` again, set it there too.

#### MQTT login

A broker that requires a login (Mosquitto `allow_anonymous false`) needs it
in one place for all services: `/etc/default/gateway-mqtt` (package
`gateway-mqtt`, only readable by root):

```sh
GATEWAY_MQTT_USERNAME="gateway"
GATEWAY_MQTT_PASSWORD="secret"
```

Empty `GATEWAY_MQTT_USERNAME` (default) = anonymous connection as before.
Values in double quotes, without `"`, `\`, `$` and `` ` ``.

- **Build:** `cp os/secrets/mqtt.conf.sample os/secrets/mqtt.conf` and fill
  it in. Git ignores everything in `os/secrets/` except the README and the
  samples ([os/secrets/README.md](../../secrets/README.md),
  `GATEWAY_SECRETS_DIR`, `GATEWAY_MQTT_LOGIN_FILE`). The build checks the
  file and installs it as `/etc/default/gateway-mqtt`. **The image and every
  bundle built with it then contain the login:** don't publish them. Without
  the file the image has no login.
- **On the gateway:** edit `/etc/default/gateway-mqtt`, then
  `/usr/libexec/gateway-os/mqtt-login restart` (restarts all running services
  that use the broker). The file is on the `/etc` overlay: it survives OTA
  updates, and a changed file stays even if a new image brings another one.
  It is part of the [backup](#backup) when it was changed on the gateway.

| Service | How it gets the broker and the login |
| --- | --- |
| `gateway-telemetry`, `gateway-io`, `espnow2mqtt`, `gateway-power-monitor` | environment (`EnvironmentFile=`). A non-empty `MQTT_USERNAME` / `MQTT_PASSWORD` in `/etc/default/gateway-telemetry` (`IO_MQTT_*` in `/etc/default/gateway-io`) still overrides it |
| `zigbee2mqtt` | `ZIGBEE2MQTT_CONFIG_MQTT_SERVER` / `_USER` / `_PASSWORD` (`mqtt-login zigbee2mqtt`). Zigbee2MQTT writes them into `configuration.yaml` the next time it saves its settings: after removing the login, delete `user` / `password` under `mqtt:` there too |
| `chirpstack-gateway-bridge` | `INTEGRATION__MQTT__AUTH__GENERIC__SERVERS` / `_USERNAME` / `_PASSWORD` (`mqtt-login chirpstack`) |
| `theengs-gateway` | `host` / `port` / `user` / `pass` in `/var/lib/theengs-gateway/theengsgw.conf` (mode 0600), set before every start, also in a configuration of an older image (`mqtt-login theengs`) |
| `wmbusmeters`, `gateway-power-monitor` (`mosquitto_pub`) | options file `mosquitto_pub` in a private directory (`XDG_CONFIG_HOME`, `/run/wmbusmeters/mqtt`, `/run/gateway-power/mqtt`), not on the command line |

The password is never on a command line (process list) or in the journal.
A wrong password: the services log the refused connection (wmbusmeters in
`/var/log/wmbusmeters/`) and keep retrying or are restarted by systemd; after
the correction and `mqtt-login restart` they connect again. TLS (8883) is
not supported yet.


### GPIO header

`gateway-io` makes the eight lines of the GPIO header X1402 (`gpio-num0..7`,
PCF8574A expander IC1404 at `0x38`, TXS0108E level shifter) entities of the Home Assistant device
"IoT-Gateway (I/O)" (`GATEWAY_IO_DEVICE_NAME`, connected via the gateway
device). `GATEWAY_IO_GPIO_CONFIG` (on the gateway `IO_GPIO_CONFIG` in
`/etc/default/gateway-io`, then `systemctl restart gateway-io`):

```text
IO_GPIO_CONFIG="gpio-num0=switch gpio-num1=switch,on gpio-num4=binary_sensor,inverted"
```

| Mode | Home Assistant | Line |
| --- | --- | --- |
| `switch` | switch, `gateway/<machine-id>/io/gpio/<line>/set` (`ON`/`OFF`) | output, off at start (`on`: on at start) |
| `binary_sensor` | binary sensor | input, polled every `IO_GPIO_POLL_MS` (100 ms), a change must be read twice (the expander's `INT` is not connected; lines with an interrupt use edges with `IO_GPIO_DEBOUNCE_MS`) |
| `off` | – | not requested |

`inverted` makes a line active low. The default is all eight lines as
binary sensors (inputs only: no line is driven until it is configured as a
switch). PCF8574 outputs are quasi-bidirectional: strong low, weak high. States are retained in `gateway/<machine-id>/io/gpio/<line>/state`
and republished every `IO_STATE_INTERVAL` seconds. CM4 IO Board: no GPIO
entities (`:board-cm4io` empty). MQTT broker: `GATEWAY_IO_MQTT_HOST`, empty = same as
gateway-telemetry.


---

### Radio channels

Five radios share the 2.4 GHz band (Wi-Fi, ESP-NOW, Bluetooth, Zigbee,
Thread). The channels are planned so that they do not overlap (ESP-NOW shares
the channel of the Wi-Fi network):

| Radio | Channel | Frequency | Set by |
|---|---|---|---|
| Wi-Fi (home network) | 1 | 2401–2423 MHz | access point (router) |
| ESP-NOW | 1 | 2401–2423 MHz | `ESPNOW_CHANNEL` (`gateway-espnow`) |
| Bluetooth LE | adaptive | 2402–2480 MHz | hops around busy channels by itself |
| Thread | 20 | 2450 MHz | `OTBR_CHANNEL` (`thread-network-init`) |
| Zigbee | 25 | 2475 MHz | `ZIGBEE2MQTT_CHANNEL` (`zigbee2mqtt`) |
| LoRaWAN | EU868 | 863–870 MHz | `global_conf.json` (no conflict with 2.4 GHz) |

802.15.4 channel *n* (Zigbee, Thread) is at 2405 + 5 × (*n* − 11) MHz, 2 MHz
wide. Wi-Fi channels are 20 MHz wide, so Wi-Fi 1 covers 802.15.4 channels
11–14, Wi-Fi 6 covers 16–19 and Wi-Fi 11 covers 21–24.

- **Zigbee 25** is one of the Zigbee Light Link channels (11, 15, 20, 25)
  that Hue, IKEA, Ledvance etc. use, every common device supports it. Avoid
  26: many devices send with reduced power there or do not support it.
- **Thread 20** sits between Wi-Fi 1 and Zigbee 25 with 25 MHz to each side.
- **Wi-Fi:** best on 5 GHz. On 2.4 GHz keep it on channel 1. With another
  Wi-Fi channel re-plan: Wi-Fi 6 → Thread 11, Zigbee 25; Wi-Fi 11 → Thread 11,
  Zigbee 15.
- **Other Zigbee networks** nearby (e.g. a second coordinator, a Hue bridge)
  should use a different channel than the gateway.

**Defaults and changing the channels:** the variables are defaults for new
networks. An existing network keeps its channel, the gateway never moves it
by itself (issue #42): a move can require pairing devices again.

- **Zigbee:** `zigbee2mqtt-channel` (ExecStartPre of `zigbee2mqtt.service`)
  writes `advanced: channel:` into `/var/lib/zigbee2mqtt/configuration.yaml`
  once, if the file has no channel yet: `ZIGBEE2MQTT_CHANNEL` for a new
  network, the channel of `coordinator_backup.json` for an existing one.
  Without the key Zigbee2MQTT would use 11 and move the network. Set the
  channel before the first device is paired. To change it later, edit
  `channel` there and `systemctl restart zigbee2mqtt`: zigbee-herdsman moves
  the network (`Mgmt_NWK_Update_req` broadcast). Mains-powered routers
  (bulbs, plugs) follow right away, sleeping battery devices (buttons,
  sensors) often miss the broadcast, some (older or Tuya/Aqara devices) have
  to be paired again.
- **Thread:** `OTBR_CHANNEL` is only used when `thread-network-init` forms a
  new network. A restored dataset or a network the gateway joined keeps its
  channel. To change it: "Change channel" of the Thread integration in Home
  Assistant (pending dataset, devices follow after 5 min without being
  commissioned again). Check with `ot-ctl channel`.
- **ESP-NOW:** `ESPNOW_CHANNEL` (on the gateway `/etc/default/espnow2mqtt`),
  set at every start of `espnow2mqtt`. `bridge/channel/set` changes it until
  the next restart. All peers must use the same channel.
- Empty `ZIGBEE2MQTT_CHANNEL` / `OTBR_CHANNEL`: Zigbee2MQTT default (11) /
  random channel.

---

## Networking

NetworkManager manages all interfaces (`systemd-networkd`/`resolved` are
removed). Classic interface names (`net.ifnames=0`): `eth0`, `wlan0`
(`GATEWAY_ETH_IFACE`, `GATEWAY_WIFI_IFACE`). The MAC address of `eth0` comes
from the OTP of the CM4 (U-Boot).

| Interface | Configuration | Purpose |
| --- | --- | --- |
| `wlan0` (Wi-Fi, `brcmfmac`) | profile created by `wifi-captive-portal` | LAN uplink, Thread backbone |
| `eth0` (Ethernet, `bcmgenet`) | `eth-dhcp`: DHCP plus static `192.168.0.2/24`. CM4 IO Board: static only, no default route | wired LAN / direct PC connection |
| `uap0` | unmanaged, virtual AP interface on `wlan0`, only while the captive portal runs | Wi-Fi setup |
| `wpan0` | `otbr-agent` | Thread |

**Wi-Fi setup:** without stored credentials, or if the connection fails,
`wifi-captive-portal` opens the access point `Gateway-Setup` with a captive
portal to choose a network. The gateway tests the connection while
the access point stays up, shows an error or the address of the
[web page](#web-page) for everything else, and closes the access point one
minute later. The CYW43455 has no AP interface of its own:
`wifi-setup` adds `uap0` to `wlan0` (`iw dev wlan0 interface add uap0 type
__ap`, locally administered MAC) and removes it again afterwards. The
portal's DNS answers every name with `192.168.4.1`, so once connected
`wifi-setup` restarts `systemd-timesyncd` if the clock is not synchronized
(it may have resolved its NTP servers while the portal ran). **Direct Ethernet:** give the PC an address in
`192.168.0.0/24` and connect to `192.168.0.2`.

The access point is open and the portal is plain HTTP: the Wi-Fi password is
readable in radio range while it is sent. The access point comes back when
the Wi-Fi fails, so once the admin password of the web page is set, a change
of the Wi-Fi needs it too. **Wired gateway:** once the admin password is set,
the access point stays off while `eth0` has a default route; unplug the cable
to get the portal back.

**Wi-Fi power save** is off for all connections (`wifi.powersave=2` in
`/etc/NetworkManager/conf.d/gateway.conf`): rev 1.x lost its Wi-Fi chip
with power save on, `brcmfmac` drops connections and adds latency with it.
**Recovery:** if `wlan0` disappears after it existed in this boot, `wifi-setup` saves the
journal (`journal-sync`) and reboots after 10 min, the only way to
power-cycle the chip. Without the uplink `otbr-agent` cannot start (exit
status 5) and all MQTT clients lose the broker.

### Web page

`gateway-web` (package `gateway-config`): settings of the gateway in the LAN,
`https://<gateway ID>.local` or its IP address (no internet needed).
The first visit sets the admin password: do it right after the Wi-Fi setup,
until then everybody in the LAN can. All steps of the setup with pictures:
[Getting Started](https://github.com/Kampi/IoT-Gateway/wiki/Getting-Started#4-first-start).

![Overview page with the broker connection and the services](../../../docs/images/setup/5-overview.png)

| Page | Setting | Stored in |
| --- | --- | --- |
| Overview | version, addresses, broker connection, services | – |
| MQTT | broker and login of all services, tested when saved | `/etc/default/gateway-mqtt` |
| Home Assistant | device name, discovery prefix of all services | `settings.env`: `GATEWAY_NAME`, `GATEWAY_HA_DISCOVERY_PREFIX` |
| Updates | update server | `settings.env`: `UPDATE_URL` |
| Backup | destination, public key, start a backup | `settings.env`: `GATEWAY_BACKUP_REMOTE` |
| Thread | hosts that may use the REST API (8081/tcp) | `settings.env`: `GATEWAY_FIREWALL_OTBR_REST_HOSTS` |
| Logs | messages of the services, the kernel and the updates from the journal, read only | – |
| Security | admin password (salted hash) | `admin` |
| Security | public SSH keys for the login as root, in addition to the key of the image | `authorized_keys` |

- `/etc/gateway-config/settings.env` only contains what was changed on the
  page. The units load it last, so it wins over `/etc/default/*`, and new
  defaults of a later image still arrive. Back to the default: remove the
  line and restart the service.
- **Certificate:** self-signed (`/etc/gateway-config/tls.crt`), created at the
  first start, browsers warn about it. Fingerprint to compare:
  `openssl x509 -in /etc/gateway-config/tls.crt -noout -fingerprint -sha256`
- **Forgotten password:** `gateway-config reset-admin` over SSH or the serial
  console (login only with `debug-tweaks`), then set a new one on the page or with `gateway-config
  admin-password`.
- `gateway-config show` prints the settings in effect without passwords.
- Radio modules and their interfaces are not part of the page.

---

## Security

- **Keys:** all keys in `os/keys/` (`GATEWAY_KEYS_DIR`,
  [os/keys/README.md](../../keys/README.md)): SSH root login, RAUC CA and
  signing key, nRF5340 MCUboot key. The keys in the repository are **public
  debug keys**: anybody with the repository can log in as root on a gateway
  built with them and sign updates it accepts. Gateways in the field need own
  keys outside git (`GATEWAY_KEYS_DIR` in `local.conf`)
- **SSH:** public key only (`/etc/ssh/sshd_config.d/ssh.conf`,
  password and keyboard-interactive login disabled), key from
  `GATEWAY_SSH_AUTHORIZED_KEYS` (default `os/keys/gateway_ed25519.pub`, empty
  = none) and the keys added on the page *Security*
  (`/etc/gateway-config/authorized_keys`)
- **Secure element:** ATECC608B at `0x60` on `/dev/i2c-0`, used from
  userspace via `cryptoauthlib` 3.7.4
- **Root password:** the default `local.conf` sets `debug-tweaks` (empty
  root password on the serial console). SSH stays key-only. Remove
  `debug-tweaks` from `EXTRA_IMAGE_FEATURES` for gateways in the field
- **Published image:** built with `make release` without own keys, logins and
  addresses, see [docs/release-image.md](docs/release-image.md)

### Firewall

`gateway-firewall` loads `/etc/nftables/gateway-firewall.nft` (table
`inet gateway_firewall`) before the network comes up. Other nftables tables
are not touched.

| Direction / interface | Allowed |
| --- | --- |
| incoming, all interfaces but `uap0` | SSH (22/tcp), web page (443/tcp, login), mDNS (5353/udp), OTBR REST API (8081/tcp, Home Assistant OTBR integration, only from `GATEWAY_FIREWALL_OTBR_REST_HOSTS`), Thread Border Agent (`OTBR_BORDER_AGENT_PORT`, 31191/udp), TREL (`OTBR_TREL_PORT`, 31192/udp), DHCP/DHCPv6 client, ICMP/ICMPv6, `GATEWAY_FIREWALL_TCP_PORTS` / `_UDP_PORTS` |
| incoming, `uap0` (open captive portal AP) | DHCP, DNS and HTTP of the portal, ICMP. **No SSH** |
| incoming, `wpan0` (Thread) | everything (SRP, DNS, ... of `otbr-agent`) |
| answers to connections of the gateway | everything (MQTT, NTP, updates, backup, ...) |
| forwarded | only between `wpan0` and the LAN (border routing, e.g. Matter controller ↔ Thread device), nothing from/to `uap0` |
| outgoing | everything |

Border Agent and TREL normally use random ports. `OTBR_BORDER_AGENT_PORT`
and `OTBR_TREL_PORT` (`gateway-os.conf`) fix them in `ot-br-posix` (build
flags, TREL with patch `0002-trel-bind-configured-udp-port-in-network-byte-order.patch`)
and open them in the firewall. Both are below the ephemeral port range.

**REST API of the border router (8081/tcp):** `otbr-agent` has no login
there, and `GET /node/dataset/active` returns the active dataset with the
network key of the Thread network: every host that reaches the port can join
the Thread network (Matter traffic has its own encryption). The Home
Assistant OTBR integration needs the port, so it is open only for the hosts
of `GATEWAY_FIREWALL_OTBR_REST_HOSTS` (`local.conf`, on the gateway
`/etc/default/gateway-firewall`): IPv4 and IPv6 addresses or prefixes, space
separated, e.g. `"192.168.1.10 fd00::10"`. Home Assistant may reach the
gateway through IPv6 (also link-local `fe80::`): add those addresses too.
The build checks the values; on the gateway entries that are no address are
skipped. `/usr/libexec/gateway-os/gateway-firewall` loads the rules and puts
the hosts in the sets `otbr_rest_v4` / `otbr_rest_v6`; if nft rejects them,
the rules are loaded without them (API only through `lo`) and the unit fails.
Scripts on the gateway use the API through `lo`, which is always allowed.

**Empty setting (default): the port is open for every host**, as before, and
the firewall logs a warning. Decided so that an OTA update doesn't break the
Home Assistant integration of existing gateways; set the hosts for every
gateway in the field. Changes on the gateway survive OTA updates (`/etc`
overlay):

```bash
echo 'GATEWAY_FIREWALL_OTBR_REST_HOSTS="192.168.1.10 fd00::10"' > /etc/default/gateway-firewall
systemctl reload gateway-firewall
nft list set inet gateway_firewall otbr_rest_v4
```

The Zigbee2MQTT frontend (8080/tcp) is closed by default:
`GATEWAY_FIREWALL_TCP_PORTS = "8080"`. On the gateway: edit
`/etc/nftables/gateway-firewall.nft` and run `systemctl reload
gateway-firewall` (not `nft -f`, it would leave the REST API sets empty); check with `nft list table inet gateway_firewall`. Turn
it off for a test: `systemctl stop gateway-firewall`.

---

## Updates (RAUC)

A/B updates with [RAUC](https://rauc.io) (`meta-rauc`, `scarthgap`). The
first installation is the wic image (see [Flashing](#flashing)). Each rootfs
slot contains its own kernel and devicetree (`/boot`), so a bundle updates
both. Layout (`wic/gateway-os-cm4.wks.in`, fixed partition numbers: RAUC
`system.conf`, boot script, preinit):

| Partition | Label | Content |
| --- | --- | --- |
| `mmcblk0p1` | `BOOT` | FAT, 128 MiB: Raspberry Pi firmware, `config.txt`, `bcm2711-rpi-cm4.dtb` (for the firmware), U-Boot (`kernel8.img`), `boot.scr` (`recipes-bsp/rpi-u-boot-scr/files/boot.cmd.in`), `uboot.env`. Mounted on `/boot/firmware`, **not updated by RAUC** |
| `mmcblk0p2` | `RFS_A` | rootfs slot A, `GATEWAY_ROOTFS_SLOT_SIZE` MiB |
| `mmcblk0p3` | `RFS_B` | rootfs slot B, same size, flashed with the same image |
| `mmcblk0p4` | `DATA` | `/data`, grown to the rest of the eMMC at the first boot |

**Boot script:** loads `boot/Image` and `boot/iot-gateway-cm4.dtb` from the
slot partition. The firmware devicetree (`${fdt_addr}`) is only used for
values the firmware fills in: its `bootargs` (memory, MAC, serial), the
Bluetooth address and the serial number (`serial-number`, from `serial#`)
are copied into the slot devicetree before `booti`. Everything else the
firmware would change in its own devicetree is not applied to the slot
devicetree, e.g. the Bluetooth pins GPIO30-33: `iot-gateway-cm4.dts` sets
them itself. Checked on a CM4 IO Board (2026-12-17): serial number
(`gateway-id`), MAC of `eth0`.

- **Persistent data:** `/sbin/preinit` (kernel argument `init=/sbin/preinit`,
  template `recipes-core/images/files/gateway-preinit.sh.in`) mounts `DATA`
  on `/data` and overlays `/etc`, `/var/lib`, `/home` and `/root` before systemd starts
  (the rootfs is read-only, see [System](#system))
  (`/data/overlay-<dir>/upper`). Wi-Fi and network settings, SSH host keys,
  `machine-id`, Zigbee and Thread networks, the backup key and the journal
  archive survive updates. Files from the new image appear unless they were
  changed on the gateway.
- **Slot selection:** U-Boot variables `BOOT_ORDER` (default `A B`),
  `BOOT_A_LEFT` / `BOOT_B_LEFT` (3 attempts each). Every boot takes one
  attempt, `rauc-mark-good.service` confirms the slot after a successful boot.
  A slot that fails 3 times is skipped, the gateway falls back to the other
  one. Environment: `uboot.env` on `BOOT` (`/etc/fw_env.config` →
  `/boot/firmware/uboot.env`, `fw_printenv`).
- **Kernel:** `recipes-kernel/linux/linux-raspberrypi/rauc.cfg` (overlayfs built
  in for preinit; loop, squashfs, dm-verity for bundles; nbd for streaming).
- **Watchdog:** a hanging kernel or systemd resets the SoC (see
  [Watchdog](#watchdog)) and counts as a failed attempt.
- **Health check:** on the first boot of a new bundle
  `gateway-health-check` waits for the important services before the slot is
  marked good, otherwise it rolls back to the previous slot right away. The
  factory image of `flash-cm4` passes without waiting (docs/ota-rauc.md,
  "Health check").
- **From Home Assistant:** update entity "GatewayOS" with installed/latest
  version and install button (`GATEWAY_UPDATE_SERVER`).
- **Update process:** building, signing, installing (streaming over HTTP,
  from Home Assistant), health check, rollback, persistent data and keys:
  [docs/ota-rauc.md](docs/ota-rauc.md).
- **Bundle:** `bitbake gateway-os-bundle` →
  `deploy/images/raspberrypi4-64/gateway-os-bundle-raspberrypi4-64.raucb`
  (format `verity`, adaptive `block-hash-index`: streaming installs only
  download blocks not already on the gateway; compatible
  `iot-gateway-cm4-<GATEWAY_BOARD>` (`GATEWAY_RAUC_COMPATIBLE`), so a CM4 IO
  Board bundle is rejected by a mainboard gateway, and rev 1.x bundles
  (`iot-gateway-<board>`) by a CM4 gateway).

```bash
scp gateway-os-bundle-raspberrypi4-64.raucb root@<gateway>:/data/
ssh root@<gateway> rauc install /data/gateway-os-bundle-raspberrypi4-64.raucb
ssh root@<gateway> reboot
ssh root@<gateway> rauc status        # booted slot, both slots "good"
```

**Signing keys** (`os/keys/rauc/`, public debug keys, see "Security"):
`ca.key.pem` / `ca.cert.pem` (CA, valid until 2046) and
`development-1.key.pem` / `development-1.cert.pem` (signing key issued by the
CA, `RAUC_KEY_FILE` / `RAUC_CERT_FILE`). The gateway only accepts bundles
signed by a key of this CA (`RAUC_KEYRING_FILE_PATH` → `/etc/rauc/ca.cert.pem`).

---

## System

- **Read-only rootfs** (`read-only-rootfs`): `/` is mounted read-only, the
  gateway writes only to `DATA` (overlays `/etc`, `/var/lib`, `/home`,
  `/root`) and tmpfs (`/run`, `/tmp`, `/var/volatile` with `/var/log`). A power
  loss cannot damage the system, every slot is exactly its image. Generated
  files go to `/run` (e.g. `/run/lora-packet-forwarder/global_conf.json`,
  `/run/gateway-id.env`). Changes outside the overlays need a new image
  (RAUC bundle).
- **zram swap** (`zram`, `/etc/default/zram`): compressed swap in RAM,
  50 % of the RAM, lz4. Buffer for memory peaks (Zigbee2MQTT/Node.js,
  Python), no swap writes to the eMMC. Check: `swapon`, `zramctl`.
- **Memory limits:** the two largest services have cgroup limits, so a leak
  kills and restarts only them, not the gateway: Zigbee2MQTT
  `MemoryHigh=384M` / `MemoryMax=512M` and `NODE_OPTIONS=--max-old-space-size=256`,
  TheengsGateway `MemoryHigh=160M` / `MemoryMax=256M` (variables in
  [Configuration Variables](#configuration-variables), sized for 1-2 GB RAM).
  Check: `systemctl status zigbee2mqtt` (Memory line), `systemd-cgtop`.
- **Diagnostics:** `nvme-cli` / `smartmontools` (`nvme smart-log /dev/nvme0`,
  `smartctl -a /dev/nvme0`, NVMe temperature in hwmon), `mmc-utils`
  (`mmc extcsd read /dev/mmcblk0 | grep -i life` = eMMC wear), `sensors`.
- **Left out of the image** (`gateway-os.conf`, `gateway-os-image.bb`):
  - `DISTRO_FEATURES` `nfs` (`rpcbind`), `nfc` (`neard`), `pcmcia`,
    `pulseaudio`, `ptest`, `debuginfod`; `MACHINE_FEATURES` `keyboard`,
    `screen`, `touchscreen`
  - busybox `syslogd` / `klogd`: journald is the only log
  - `getty@` / `autovt@` on the virtual terminals (masked) and the
    framebuffer driver of the firmware (`&fb`, `bcm2708-fb`, disabled in
    the devicetree): no display, the console is the serial port
    (`serial-getty@` stays). `/dev/fb0` remains: U-Boot adds a
    `simple-framebuffer` for its own boot screen (about 7 MiB RAM)
  - `nvme-hostnqn` (NVMe over Fabrics) and `systemd-network-generator`
    (systemd-networkd) are masked
  - not all kernel modules (`kernel-modules`), only `GATEWAY_KERNEL_MODULES`
    in `gateway-os-image.bb`: a new driver as module must be added there
  - not all Python modules (`python3-modules`): every recipe lists the
    Python modules it needs in `RDEPENDS`
  - no package management (opkg): the rootfs is read-only, updates are
    RAUC bundles

---

## Watchdog

systemd drives the BCM2711 watchdog (`bcm2835_wdt`, `/dev/watchdog0`, at
most 15 s): `RuntimeWatchdogSec=15s`, `RebootWatchdogSec=5min`
(`recipes-core/systemd/systemd-conf/10-gateway-watchdog.conf`). If the kernel
or PID 1 hang for 15 s, the SoC resets. Check:
`systemctl show -p RuntimeWatchdogUSec`.

---

## Logging

- **Journal:** in RAM (`/run/log/journal`, 64 MB), archived every 15 min to
  eMMC `/var/lib/journal-archive/` (gzip, 256 MB ring buffer,
  `journal-sync.timer`). Read with `zcat /var/lib/journal-archive/<file>.log.gz`
- **`/var/log` is RAM**, every log has a size limit. `logrotate` runs hourly,
  services ship their rule in `/etc/logrotate.d/` (`copytruncate` for programs
  without a reopen signal):

| Log | Location | Limit |
| --- | --- | --- |
| systemd journal | `/run/log/journal` (RAM) | `RuntimeMaxUse=64M` (journald) |
| Journal archive | `/var/lib/journal-archive` (eMMC) | ring buffer, 256 MB (`journal-sync`) |
| syslog (`/var/log/messages`) | RAM | busybox `syslogd`, 200 KB + 1 rotation |
| wmbusmeters | `/var/log/wmbusmeters/` (RAM) | logrotate: 1 MB, 3 compressed generations |
| Zigbee2MQTT | `/var/lib/zigbee2mqtt/log/` | Zigbee2MQTT keeps the last 10 log directories |

---

## Backup

`gateway-backup.timer` (daily) packs all persistent data, the changes in the
`/etc`, `/var/lib`, `/home` and `/root` overlays on `DATA`
(`/data/overlay-<dir>/upper`): Wi-Fi and network settings, SSH host keys,
`machine-id` (identifies the gateway in Home Assistant), hostname,
Zigbee2MQTT (coordinator DB and network backup), Thread dataset and the
backup key. Also the settings, admin password hash and TLS key of the
[web page](#web-page) (`/etc/gateway-config`) and the MQTT login (`/etc/default/gateway-mqtt`, if changed on
the gateway; Zigbee2MQTT and Theengs Gateway keep a copy in their
configuration on `/var/lib`): keep the archives on a host only you can
read. Not included: the journal archive. The archive
`<GATEWAY_ID>-<timestamp>.tar.gz` (e.g. `iot-gateway-a1b2c3d4-20261114-000030.tar.gz`,
GNU tar with xattrs, a few MB) is pushed via `rsync`/ssh to
`GATEWAY_BACKUP_REMOTE` (`local.conf`, on the gateway
`/etc/default/gateway-backup`). Without a destination the run is skipped.
Old archives are not deleted on the backup host.

The result of each run is kept in `/var/lib/gateway-backup/` (`last-result`,
`last-success`) and shown in Home Assistant as "Last Backup" and "Backup"
(problem), see [MQTT](#mqtt). Both are unknown until the first run. After setting the destination on
the gateway: `systemctl restart gateway-telemetry`.

Setup:

1. Backup host (e.g. the NAS): user with SSH access and a target directory.
2. After the first boot, `journalctl -u gateway-backup-keygen` shows the
   gateway's public key (`/etc/gateway-backup/id_ed25519.pub`). Add it to the
   backup user's `authorized_keys`. A new flash (`flash-cm4`) creates a new
   key; restoring a backup brings the old one back.
3. `GATEWAY_BACKUP_REMOTE = "backup@192.168.1.10:/volume1/backups/gateway/"`
   in `local.conf` (or in `/etc/default/gateway-backup` on the gateway).
4. Test: `systemctl start gateway-backup`, `journalctl -u gateway-backup`.

Restore (same or replacement gateway, also after a new flash):

```bash
scp iot-gateway-a1b2c3d4-<timestamp>.tar.gz root@<gateway>:/data/restore.tar.gz
ssh root@<gateway> reboot
```

`/sbin/preinit` unpacks it before the overlays are mounted, replaces their
contents and renames the archive to `restore.tar.gz.done` (`.failed` if it
cannot be unpacked, the current data stay). The gateway then has the backed
up identity (`machine-id`, hostname, Zigbee2MQTT base topic), so Home
Assistant keeps its devices and entities.

`thread-network-init` restores the Thread dataset if `otbr-agent` has none.
On a gateway that already runs another network, set it with
`ot-ctl dataset set active $(cat /var/lib/gateway-os/thread-dataset.hex)`
(between `ot-ctl thread stop` / `ifconfig down` and `ifconfig up` / `thread start`).

---

## Maintainer

- [Daniel Kampert](mailto:DanielKampert@kampis-elektroecke.de)