<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 Daniel Kampert -->

# Release image

A ready-made image of GatewayOS for the mainboard, so nobody has to build it
for the first start (#46). Everything that belongs to one gateway is set on its
[web page](../README.md#web-page): MQTT broker, update server, SSH key.

---

## What is different

| | Normal build | Release image |
| --- | --- | --- |
| Configuration | `build/conf/local.conf` | `conf/templates/gateway-os-release/local.conf.sample`, written to `build-release/conf` before every build |
| MQTT broker and login | `local.conf`, `os/secrets/mqtt.conf` | none (`localhost`), set on the gateway |
| Zigbee network | optional from `os/secrets/zigbee2mqtt/` | new network at the first start |
| SSH key | `GATEWAY_SSH_AUTHORIZED_KEYS` | none, added on the page *Security* |
| Root password | empty with `debug-tweaks` | no login on the serial console |
| RAUC keys | public debug keys or `GATEWAY_KEYS_DIR` | private release key |
| nRF5340 firmware | public debug key or `GATEWAY_KEYS_DIR` | public debug key on purpose: everybody can build and flash an own Thread firmware, flashing needs root on the gateway or SWD |

The build stops if the root file system contains a login, a private key, an
SSH key, the public debug CA, data of a Zigbee or Thread network or a private
IPv4 address (`classes/gateway-release.bbclass`).

> **Forgotten admin password:** without an SSH key there is no way to log in
> and reset it, the CM4 has to be flashed again. Add an SSH key after the setup.

---

## Keys (once)

```bash
cd os
scripts/create-release-keys.sh          # ~/gateway-release-keys, asks for a passphrase
```

Move `ca.key.pem` to an offline medium and keep a second copy of all files.
`release-1.key.pem` signs the bundles and stays on the build PC. If it gets
lost or stolen, issue a new one with the CA ([ota-rauc.md](ota-rauc.md#7-keys)).
Without both keys no gateway in the field can be updated any more.

---

## Build

1. Set `DISTRO_VERSION` in `conf/distro/gateway-os.conf`, commit everything
2. Build:

   ```bash
   cd os
   make release                         # KEYS=<folder> for another key folder
   ```

The files are in `os/export/gateway-os-<version>/`:

| File | Content |
| --- | --- |
| `gateway-os-<version>-mainboard.wic.bz2` / `.wic.bmap` | image for the first flash ([flashing-cm4.md](flashing-cm4.md)) |
| `gateway-os-<version>-mainboard.raucb` | update bundle |
| `gateway-os-<version>-mainboard-licenses.txt` | packages of the image and their licenses, the texts are in `/usr/share/common-licenses` of the image |
| `gateway-os-<version>-sources.tar` | sources and patches of the GPL, LGPL, MPL and EPL packages, in parts if it is larger than 2 GiB (`cat *.part* > sources.tar`) |
| `SHA256SUMS` | checksums |

---

## Publish

Flash the files on an empty CM4 and test the first start before (#43). The tag
is `os-<version>`: a tag `x.y.z` starts the hardware release.
`--latest=false` keeps the hardware release as the latest one, the website
uses it.

```bash
V=2.0.0
git tag "os-$V" && git push origin "os-$V"
gh release create "os-$V" --verify-tag --latest=false --title "GatewayOS $V" \
    --notes-file <release notes> os/export/gateway-os-$V/*
```
