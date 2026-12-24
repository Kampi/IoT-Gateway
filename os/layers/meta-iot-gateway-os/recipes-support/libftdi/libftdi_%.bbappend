# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

# ftdi_eeprom (package ftdi-eeprom) programs the EEPROM of the FT230XQ of the
# RS485 port (CBUS0 = TXDEN), see gateway-rs485.
PACKAGECONFIG:append = " ftdi-eeprom"
