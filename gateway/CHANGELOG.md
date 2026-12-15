# Changelog

## [Unreleased]

**Added:**

- Connect the TUSB320 IC1703 to the SoM through I2C (address 0x47) and INT (SODIMM pin 208) to detect the role and the available current of the USB-C port (#14)
- Add the USB 2.0 hub IC1702 (USB2514BT, 4 ports) on USB_2 of the SoM on the new USB sheet: ports 1 to 3 non-removable, battery charging disabled (#9)
- Add an RS485 port X1405 with the USB-UART IC1406 (FT230XQ) on port 3 of the hub, the transceiver IC1407 (THVD1400D), the TVS diode D1402 (SM712) and a switchable 120 Ohm termination (JP1402) (#9)
- Add the ESP32-C3 module M1801 (ESP32-C3-WROOM-02U-N4) as ESP-NOW bridge on port 2 of the hub with its own LDO IC1801, ESP-Power-Enable on SODIMM 222 and ESP-Enable on SODIMM 220 (#9)

**Changed:**

- Move the USB-C OTG port (X1701, IC1703) from the Peripherals sheet to the USB sheet and rename its signals to USB-OTG and USB-Perip (#9)
- Replace the 0402 parts of the USB hub and the RS485 port with 0805 parts (#9)
- Update the SoM pin table on the Interface - Tree sheet and docs/pinout-config.xml (#9)
- Replace the 10 uF capacitors with KGM21FS61E106KU (25 V, X6S) (#16)
- Replace the 470 nF capacitors C705 and C706 with KAF21KR71H474MU (#17)
- Replace the 10 uH inductor L1501 with 744314101 (#18)
- Replace the LDOs IC703, IC1001, IC1101, IC1201 and IC1301 with TLV75733PDYDR (#19)
- Replace the level shifter IC1403 with TXS0108EPWR (#20)
- Replace R705, R806, R1002, R1104, R1202 and R1302 with the ELF variants (#21)
- Replace R803 and R902 with 1 % resistors (#22)
- Replace R807 with AC0805FR-0722K6L (#23)

**Fixed:**

- Use the TXB0102DCU symbol for IC1102 and IC1303 (#24)
- Correct the datasheet links of X601 and IC801 (#25)
- Correct the Mouser part numbers of the resistors (#26)
- Add the company name to the title block (#27)
- Use the project name as title of the generated documents (#28)
- Hide unused columns of the revision history (#29)
- Labels of the LEDs and connectors missing on the silkscreen of the Gerbers (#11)
- NVMe slot doesn't work: PCIe.RX_N on the wrong SODIMM pin, PERST# and CLKREQ# swapped on the M.2 socket, no level shifter and no pull-down for PERST# (#15)
- Use the 1.8 V LDO TLV75718PDBV for IC705 on +1V8 (#30)
- Ready LED LED901 much darker than the other LEDs: R902 changed to 150R and Q901 to PMV16XN (#33)
- Status output ST of IC601 has a pull-down instead of a pull-up: R604 replaced by the pull-up R613 to +3V3 (#32)
- Solder paste missing on PGND, VCC and RESET of IC701 (LM62460): footprint updated from the library (#36)
- CAN controller doesn't start without an external module: on-board CAN transceiver IC1405 (TCAN1044V, VIO 1.8 V, STB tied to GND) instead of the level shifter TXB0102, ESD protection D1401 (ESD2CAN24), common-mode choke FL1401 (ACT45B), 120R termination through the solder jumper JP1401 and X1404 with CAN_H, CAN_L and GND only (#35)
- Too much solder paste on the pads: global solder paste ratio of -10 %, exposed pad of IC702 split into 2 x 2 paste windows and explicit paste margins of 0 removed from M1201 (#37)
- USB-C port doesn't work: D+ and D- swapped at the USB-C receptacle X1701 (#40)

**Removed:**

- Remove the second I2C port, its connector X1405 is used for RS485 (#9)

## [1.0.0] - 2026-10-30

**Added:**

- Initial release

[unreleased]: https://github.com/Kampi/IoT-Gateway/compare/1.0.0...HEAD
[1.0.0]: https://github.com/Kampi/IoT-Gateway/compare/2c87805c7de60d0e1c24a89913d6d8fa62eba933...1.0.0
