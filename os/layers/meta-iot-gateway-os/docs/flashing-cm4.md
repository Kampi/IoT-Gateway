<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Daniel Kampert -->

# Flashing the CM4

The IoT-Gateway rev 2.0.0 has no USB device port: the CM4 is programmed on
the Raspberry Pi CM4 IO Board and then fitted into the gateway. This is
needed

- once per CM4 (first image and bootloader EEPROM configuration),
- for changes that a RAUC bundle cannot bring: `BOOT` partition (firmware,
  `config.txt`, U-Boot, boot script), EEPROM configuration, partition layout,
- to recover a gateway that does not boot any more.

Everything else is updated over the air ([ota-rauc.md](ota-rauc.md)).

---

## What is written

| Target | Content | Source |
| --- | --- | --- |
| SPI EEPROM | bootloader configuration: `BOOT_ORDER=0xf1` (eMMC only, retry), `POWER_OFF_ON_HALT=1`, `WAKE_ON_GPIO=0`, `ENABLE_SELF_UPDATE=0`, `BOOT_UART=0` | `os/scripts/cm4/boot.conf` + `pieeprom.original.bin` of usbboot |
| eMMC | `BOOT`, `RFS_A`, `RFS_B`, `DATA` (wic image, both slots with the same rootfs) | `gateway-os-image-raspberrypi4-64.rootfs.wic.bz2` + `.wic.bmap` |

`POWER_OFF_ON_HALT=1` is required by the battery circuit: after `poweroff`
the PMIC of the CM4 switches off, the GPIOs lose their levels and the
pull-down on `Battery-Backup-Enable` disconnects the cell (README "Battery
and sensors"). The gateway starts again when its supply is switched off and
on.

---

## Host setup

Any Linux host works; the flashing station is a Raspberry Pi set up by
`scripts/raspberry-pi/setup-flash-station.sh`:

```bash
git clone https://github.com/Kampi/IoT-Gateway.git
sudo IoT-Gateway/scripts/raspberry-pi/setup-flash-station.sh [--no-network]
```

It builds `rpiboot` from [usbboot](https://github.com/raspberrypi/usbboot)
in `/usr/local/src/usbboot`, installs `bmap-tools`, `flash-cm4`
(`/usr/local/bin`) and nginx with `/var/www/html/bundles/` (RAUC update
server) and `/var/www/html/images/` (wic images), and sets up `eth0` with the
static address `192.168.0.1/24` towards a gateway on the bench.

On a build host: build `rpiboot` (`git clone --depth 1
https://github.com/raspberrypi/usbboot && make -C usbboot`), install
`bmap-tools`, then `make flash` in `os/` with `USBBOOT_DIR=<usbboot checkout>`.

---

## Flashing

1. CM4 on the IO Board, jumper **`nRPIBOOT` (J2)** fitted, USB slave port
   **J11** (micro USB) to the host, IO Board powered.
2. Run (needs `rpiboot` and `bmap-tools`; with the Debian package `rpiboot`
   use `USBBOOT_DIR=/usr/share/rpiboot`)

   ```bash
   flash-cm4 --image /var/www/html/images/gateway-os-image-raspberrypi4-64.rootfs.wic.bz2
   # or on the build host, newest image of build/deploy/images/raspberrypi4-64/
   make flash
   ```

   The script
   1. builds the EEPROM image from `boot.conf` (`update-pieeprom.sh` of
      usbboot) and writes it with `rpiboot -d recovery`
      (`recovery_reboot=1`: the CM4 reboots into USB boot mode afterwards),
   2. loads `mass-storage-gadget64` with `rpiboot`: the eMMC appears as a new
      USB drive (detected automatically, or `--device /dev/sdX`),
   3. refuses devices smaller than the image (`ImageSize` of the `.bmap`,
      minimum is a CM4 with 8 GB eMMC), asks before
      writing (`--yes` skips the question), writes the image with
      `bmaptool copy`.
3. Remove the jumper and fit the CM4 into the gateway. The first boot grows
   `DATA` to the rest of the eMMC and creates the overlays. CM4 IO Board dev
   setup (`cm4io`): unplug the USB cable from J11 as well, otherwise the USB
   hub of the IO Board stays off and the USB-A ports (LoRa, Zigbee stick)
   show no devices.

Options: `--no-eeprom` (image only, e.g. a second flash), `--eeprom-only`.
Environment: `USBBOOT_DIR`, `RPIBOOT`, `MACHINE`, `IMAGE`, `DEVICE`.

A re-flash formats `DATA`: Wi-Fi, Zigbee and Thread networks, SSH host keys
and the `machine-id` are lost. Restore them from a backup afterwards (README
"Backup"), then Home Assistant keeps its devices.

---

## Secure boot

Not enabled. The CM4 supports signed boot images (key hash in the OTP,
`boot.img` instead of a FAT `BOOT`), which does not fit the U-Boot / A/B
layout used here and cannot be undone once the OTP is written. RAUC bundles
are signed in any case (ota-rauc.md, "Keys").

---

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| `rpiboot` waits forever (`Waiting for BCM2835/6/7/2711/2712...`) | `nRPIBOOT` jumper not fitted, cable on the wrong port (J11 is the USB slave port) or a charge-only cable. Power-cycle the IO Board after fitting the jumper |
| `eMMC of the CM4 did not show up` | `mass-storage-gadget64` missing in `USBBOOT_DIR` (old usbboot: legacy `msd/`, slow), or the drive needs more than 60 s: give `--device` |
| IO Board: `lsusb` shows only the root hub, no `/dev/lora` / `/dev/zigbee` | USB cable still on J11: unplug it |
| `smaller than the image` | Lite module (no eMMC) or `GATEWAY_ROOTFS_SLOT_SIZE` too large for the eMMC (default 2048 MiB fits 8 GB) |
| gateway does not boot, no output on X901 | `BOOT_UART=1` in `boot.conf` shows the bootloader output on the debug console; check `BOOT_ORDER` with `rpi-eeprom-config` on a running system |
| boots, but always the same slot after an update | U-Boot environment on `BOOT` (`uboot.env`): `fw_printenv BOOT_ORDER`, ota-rauc.md "Troubleshooting" |
