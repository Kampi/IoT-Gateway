# Changelog

## [Unreleased]

**Changed:**

- Replace the 10 uF capacitors with KGM21FS61E106KU (25 V, X6S)
- Replace the 470 nF capacitors C705 and C706 with KAF21KR71H474MU
- Replace the 10 uH inductor L1501 with 744314101
- Replace the LDOs IC703, IC1001, IC1101, IC1201 and IC1301 with TLV75733PDYDR
- Replace the level shifter IC1403 with TXS0108EPWR
- Replace R705, R806, R1002, R1104, R1202 and R1302 with the ELF variants
- Replace R803 and R902 with 1 % resistors
- Replace R807 with AC0805FR-0722K6L

**Fixed:**

- Use the TXB0102DCU symbol for IC1102 and IC1303
- Correct the datasheet links of X601 and IC801
- Correct the Mouser part numbers of the resistors
- Add the company name to the title block
- Use the project name as title of the generated documents
- Hide unused columns of the revision history
- Labels of the LEDs and connectors missing on the silkscreen of the Gerbers (#11)
- PCIe.RX_N on the wrong SODIMM pin of the SoM, the NVMe slot doesn't work (#15)

## [1.0.0] - 2026-10-30

**Added:**

- Initial release

[unreleased]: https://github.com/Kampi/IoT-Gateway/compare/1.0.0...HEAD
[1.0.0]: https://github.com/Kampi/IoT-Gateway/compare/2c87805c7de60d0e1c24a89913d6d8fa62eba933...1.0.0
