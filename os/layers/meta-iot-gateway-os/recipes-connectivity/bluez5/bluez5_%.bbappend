# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

# meta-raspberrypi adds pi-bluetooth (hciuart.service, btuart) to bluez5.
# The gateway attaches the CYW43455 Bluetooth with the kernel serdev driver
# (hci_uart_bcm, devicetree node under uart0, wireless.cfg); hciuart would
# open the same UART again, fails and leaves the system "degraded".
RDEPENDS:${PN}:remove = "pi-bluetooth"
