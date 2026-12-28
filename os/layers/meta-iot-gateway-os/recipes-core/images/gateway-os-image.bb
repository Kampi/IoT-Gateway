# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

SUMMARY = "GatewayOS Production Image"
LICENSE = "MIT"

inherit core-image
# Release build (scripts/build-release.sh): no secrets, debug keys or empty passwords
inherit ${@'gateway-release' if d.getVar('GATEWAY_RELEASE') == '1' else ''}

# ---------------------------------------------------------------------------
# A/B updates with RAUC (see README "Updates (RAUC)")
#
# eMMC layout (wic/gateway-os-cm4.wks.in, written on the CM4 IO Board with
# scripts/flash-cm4.sh):
#   mmcblk0p1  BOOT   FAT, firmware, config.txt, U-Boot, boot.scr (slot selection), uboot.env
#   mmcblk0p2  RFS_A  rootfs slot A, GATEWAY_ROOTFS_SLOT_SIZE MiB
#   mmcblk0p3  RFS_B  rootfs slot B, GATEWAY_ROOTFS_SLOT_SIZE MiB
#   mmcblk0p4  DATA   rest of the eMMC, /data (overlays for /etc, /var/lib, /home)
# Each slot boots its own kernel and devicetree from /boot, so a RAUC bundle
# (gateway-os-bundle) updates kernel and devicetree together with the rootfs.
# BOOT is not part of an update: firmware, config.txt and U-Boot stay as
# they were flashed.
# ---------------------------------------------------------------------------

# ext4 image of the rootfs for the RAUC bundle, wic image (+ bmap) for the
# first flash. The ext4 size must be a multiple of 4 KiB for adaptive updates
# (block-hash-index), IMAGE_ROOTFS_ALIGNMENT is in KiB.
IMAGE_FSTYPES = "ext4 wic.bz2 wic.bmap"
IMAGE_ROOTFS_ALIGNMENT = "4"
WKS_FILE = "gateway-os-cm4.wks.in"
WKS_FILE_DEPENDS:append = " e2fsprogs-native dosfstools-native mtools-native"
# fstab comes from base-files, wic must not add the partitions
WIC_CREATE_EXTRA_ARGS = "--no-fstab-update"

# BOOT: firmware files (config.txt, cmdline.txt, start4.elf, ...), the
# devicetree the firmware and U-Boot use, U-Boot as kernel8.img and the boot
# script. No kernel, no overlays: they come from the rootfs slot.
IMAGE_BOOT_FILES = " \
    ${BOOTFILES_DIR_NAME}/* \
    bcm2711-rpi-cm4.dtb \
    u-boot.bin;${SDIMG_KERNELIMAGE} \
    boot.scr \
"

IMAGE_FEATURES += " \
    ssh-server-openssh \
    overlayfs-etc \
    read-only-rootfs \
"

# Read-only rootfs: everything the gateway writes goes to DATA (overlays of
# /etc, /var/lib, /home, /root) or to tmpfs (/run, /tmp, /var/volatile). A
# power loss cannot damage the system, every slot is exactly its image.
#
# /sbin/preinit (kernel argument init=/sbin/preinit, see boot.cmd.in) mounts
# DATA on /data and overlays /etc, /var/lib, /home and /root before systemd
# starts. It must not remount / read-write: /data and the overlay targets
# exist in the image (gateway_data_mountpoint). At the first boot it grows
# DATA to the end of the eMMC.
OVERLAYFS_ETC_MOUNT_POINT = "/data"
OVERLAYFS_ETC_DEVICE = "/dev/mmcblk0p4"
OVERLAYFS_ETC_FSTYPE = "ext4"
OVERLAYFS_ETC_MOUNT_OPTIONS = "defaults,noatime"
# Keep /sbin/init (and allow package-management): preinit is a separate file
OVERLAYFS_ETC_USE_ORIG_INIT_NAME = "0"
OVERLAYFS_ETC_INIT_TEMPLATE = "${THISDIR}/files/gateway-preinit.sh.in"
OVERLAYFS_ETC_CREATE_MOUNT_DIRS = "0"

gateway_data_mountpoint() {
    install -d ${IMAGE_ROOTFS}/data ${IMAGE_ROOTFS}/home ${IMAGE_ROOTFS}${ROOT_HOME}
    # BOOT partition (U-Boot environment for RAUC / fw_setenv, config.txt)
    install -d ${IMAGE_ROOTFS}/boot/firmware
}
ROOTFS_POSTPROCESS_COMMAND += "gateway_data_mountpoint"
do_rootfs[file-checksums] += "${THISDIR}/files/gateway-preinit.sh.in:True"

# Kernel and devicetree in the rootfs (/boot), loaded by U-Boot from the slot.
# The kernel package installs /boot/Image as a symlink to the versioned
# file; replace it by the file itself, so U-Boot does not depend on ext4
# symlink support.
gateway_boot_files() {
    kernel=${IMAGE_ROOTFS}/boot/${KERNEL_IMAGETYPE}
    if [ -L "${kernel}" ]; then
        target=$(readlink "${kernel}")
        mv -f "${IMAGE_ROOTFS}/boot/$(basename "${target}")" "${kernel}"
    fi
    [ -f "${kernel}" ] || bbfatal "Kernel ${KERNEL_IMAGETYPE} missing in /boot of the rootfs"
    [ -f "${IMAGE_ROOTFS}/boot/${GATEWAY_DTB}" ] || bbfatal "${GATEWAY_DTB} missing in /boot of the rootfs"
}
ROOTFS_POSTPROCESS_COMMAND += "gateway_boot_files"

# The rootfs must fit into a slot with 20 % headroom for later updates
python gateway_check_slot_size() {
    import os
    rootfs = d.getVar('IMAGE_ROOTFS')
    used = 0
    for root, dirs, files in os.walk(rootfs):
        for name in files:
            path = os.path.join(root, name)
            if not os.path.islink(path):
                used += os.lstat(path).st_blocks * 512
    used_mib = used / (1024 * 1024)
    slot_size = int(d.getVar('GATEWAY_ROOTFS_SLOT_SIZE'))
    if used_mib > slot_size * 0.8:
        bb.fatal("rootfs (%d MiB) does not fit into GATEWAY_ROOTFS_SLOT_SIZE (%d MiB) with 20 %% headroom" % (used_mib, slot_size))
    bb.note("rootfs: %d MiB of %d MiB per slot" % (used_mib, slot_size))
}
gateway_check_slot_size[vardeps] += "GATEWAY_ROOTFS_SLOT_SIZE"
ROOTFS_POSTPROCESS_COMMAND += "gateway_check_slot_size"

# Custom services
IMAGE_INSTALL:append = " \
    thread-network-init \
    wifi-captive-portal \
    gateway-logging \
    gateway-backup \
    gateway-telemetry \
    gateway-mqtt \
    gateway-config \
    gateway-id \
    nrf5340-rcp-firmware \
    cc2652p-firmware \
    gateway-power-monitor \
    gateway-module-reset \
    gateway-io \
    gateway-rs485 \
    gateway-espnow \
    gateway-usb-storage \
    gateway-ready-led \
    gateway-firewall \
    zram \
"

# Diagnostics: NVMe SSD, eMMC health, hardware sensors, bootloader EEPROM
IMAGE_INSTALL:append = " \
    nvme-cli \
    smartmontools \
    mmc-utils \
    lmsensors-sensors \
    rpi-eeprom \
"

# A/B updates
IMAGE_INSTALL:append = " \
    rauc \
    rauc-mark-good \
    gateway-health-check \
    e2fsprogs-resize2fs \
    e2fsprogs-e2fsck \
    util-linux-sfdisk \
    util-linux-partx \
    libubootenv-bin \
    kernel-image \
    kernel-devicetree \
"

IMAGE_INSTALL:append = " \
    htop \
    curl \
    tmux \
    avahi-daemon \
    mosquitto-clients \
    ot-br-posix \
    wmbusmeters \
    zigbee2mqtt \
    theengs-gateway \
    lora-packet-forwarder \
    chirpstack-gateway-bridge \
    cryptoauthlib \
    networkmanager \
    networkmanager-nmcli \
    iw \
    linux-firmware-rpidistro-bcm43455 \
    bluez-firmware-rpidistro-bcm4345c0-hcd \
    bluez5 \
    libgpiod \
    libgpiod-tools \
    i2c-tools \
    nano \
    mcumgr \
"

# Python packages. Not python3-modules (tkinter, idle, 2to3, unittest...):
# every service declares the Python modules it needs (RDEPENDS).
IMAGE_INSTALL:append = " \
    python3 \
    python3-requests \
    python3-paho-mqtt \
"
BAD_RECOMMENDATIONS += "python3-modules"

# Kernel modules (instead of all of them via kernel-modules): Wi-Fi and
# Bluetooth (CYW43455), the crypto Bluetooth / wpa_supplicant ask for over
# AF_ALG, netfilter for gateway-firewall (nftables core is built in), USB
# serial adapters not built in (CH341, PL2303 Zigbee sticks), IPv6, FUSE.
# Built in: USB ACM / CP210x / FTDI, TUN, nf_tables, zram, overlayfs, NVMe,
# the I2C sensors (INA219, MAX17048, PCF85063, PCF8574A), watchdog, LEDs.
GATEWAY_KERNEL_MODULES = " \
    aes-arm64 aes-generic libaes cmac ecc ecdh-generic \
    af-alg algif-hash algif-skcipher \
    bluetooth btbcm hci-uart rfkill \
    cfg80211 brcmfmac brcmfmac-wcc brcmutil \
    ipv6 sch-fq-codel fuse uio uio-pdrv-genirq \
    raspberrypi-gpiomem raspberrypi-hwmon \
    nf-conntrack nf-defrag-ipv4 nf-defrag-ipv6 nft-ct nft-limit nft-log \
    nft-reject nft-reject-inet nft-reject-ipv4 nft-reject-ipv6 \
    nf-reject-ipv4 nf-reject-ipv6 \
    nft-fib nft-fib-inet nft-fib-ipv4 nft-fib-ipv6 nft-nat nft-masq nf-nat \
    ch341 pl2303 \
"
IMAGE_INSTALL:append = " ${@' '.join('kernel-module-' + m for m in d.getVar('GATEWAY_KERNEL_MODULES').split())}"

# Units the gateway does not need: no display (getty@/autovt@ on the virtual
# terminals; serial-getty@ is a separate template and stays), no NVMe over
# Fabrics (nvme-hostnqn of nvme-cli), no systemd-networkd
# (systemd-network-generator). Masked, because the systemctl of the build
# only knows enable, mask and preset-all.
gateway_disable_units() {
    systemctl --root=${IMAGE_ROOTFS} mask getty@.service autovt@.service \
        nvme-hostnqn.service systemd-network-generator.service
}
ROOTFS_POSTPROCESS_COMMAND += "gateway_disable_units"
