SHELL := /bin/bash

.PHONY: clean repo setup dtb flash espnow-firmware release

LAYERS_DIR := ${PWD}/layers/
MACHINE ?= raspberrypi4-64
KERNEL_SRC := ${PWD}/build/tmp/work-shared/${MACHINE}/kernel-source
KERNEL_BUILD = $(firstword $(wildcard ${PWD}/build/tmp/work/raspberrypi4_64-poky-linux/linux-raspberrypi/*/linux-raspberrypi4_64-standard-build))
DTS_FILE := iot-gateway-cm4.dts
DTS_LAYER_PATH := ${PWD}/layers/meta-iot-gateway-os/recipes-kernel/linux/linux-raspberrypi/${DTS_FILE}
DTB_TARGET := broadcom/iot-gateway-cm4.dtb

setup:
	@echo "Installing Yocto/OpenEmbedded (Scarthgap) build dependencies..." && \
	sudo apt-get update && \
	sudo apt-get install -y \
		gawk wget git diffstat unzip texinfo gcc build-essential chrpath \
		socat cpio python3 python3-pip python3-pexpect python3-git \
		python3-jinja2 python3-subunit xz-utils debianutils iputils-ping \
		zstd liblz4-tool lz4 file locales libacl1 gettext-base \
		bmap-tools; \
	echo "Enabling en_US.UTF-8 locale (required by BitBake)..." && \
	sudo locale-gen en_US.UTF-8; \
	if ! command -v repo >/dev/null 2>&1; then \
		echo "Installing 'repo' tool to /usr/local/bin..." && \
		sudo curl -fsSL https://storage.googleapis.com/git-repo-downloads/repo -o /usr/local/bin/repo && \
		sudo chmod a+x /usr/local/bin/repo; \
	else \
		echo "'repo' already installed."; \
	fi

clean:
	@echo "Cleaning up..." && \
	rm -rf .repo export; \
	if [ -d "./build" ]; then \
		rm -rf ./build/tmp*;\
		rm -rf ./build/deploy*;\
	fi

# Rebuild only the gateway devicetree in the kernel tree of the last build
dtb:
	@[ -n "${KERNEL_BUILD}" ] || { echo "Kernel build directory not found, run 'bitbake virtual/kernel' first"; exit 1; } && \
	echo "Syncing ${DTS_FILE} into the kernel source tree..." && \
	cp ${DTS_LAYER_PATH} ${KERNEL_SRC}/arch/arm64/boot/dts/broadcom/ && \
	echo "Building ${DTB_TARGET}..." && \
	DTC_FLAGS=-@ $(MAKE) -C ${KERNEL_SRC} ARCH=arm64 O=${KERNEL_BUILD} ${DTB_TARGET} && \
	echo "Done: ${KERNEL_BUILD}/arch/arm64/boot/dts/${DTB_TARGET}"

# All layers from local_manifest.xml (standalone manifest, no manifest repository).
# The meta-iot-gateway-os layer is part of this repository and not fetched.
repo:
	@echo "Initializing the layers of local_manifest.xml..." && \
	repo init --standalone-manifest -u file://${PWD}/local_manifest.xml && \
	echo "Syncing repo..." && \
	repo sync

# Write gateway-os-image and the bootloader EEPROM configuration to a CM4 on
# the CM4 IO Board (nRPIBOOT jumper fitted, USB slave port to this host):
#   make flash [IMAGE=<.wic.bz2>] [DEVICE=/dev/sdX]
flash:
	@IMAGE="$(IMAGE)" DEVICE="$(DEVICE)" MACHINE="$(MACHINE)" ./scripts/flash-cm4.sh

# Build the firmware of the ESP32-C3 (PlatformIO) and copy it into the layer
PIO ?= $(firstword $(shell command -v pio) $(wildcard ${HOME}/.platformio/penv/bin/pio))
ESPNOW_FW_DIR := $(CURDIR)/../firmware/ESP32-C3
espnow-firmware:
	@[ -n "$(PIO)" ] || { echo "PlatformIO (pio) not found"; exit 1; } && \
	$(PIO) run -d ${ESPNOW_FW_DIR} -e release && \
	cp ${ESPNOW_FW_DIR}/.pio/build/release/espnow-bridge.bin \
		$(CURDIR)/layers/meta-iot-gateway-os/recipes-connectivity/gateway-espnow/files/

# Image and bundle for a GitHub release, without own keys and secrets:
#   make release [KEYS=<folder of scripts/create-release-keys.sh>]
release:
	@./scripts/build-release.sh $(if $(KEYS),--keys "$(KEYS)")
