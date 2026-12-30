# Changelog

## [Unreleased]

**Fixed:**

- Title page of the assembly document: the views of the board are no longer cut off and the spacer marks of X1001 are hidden (#45)

## [2.0.0] - 2026-12-28

**Added:**

- Add the USB-A port X1701 on port 2 of the hub IC1701: 0.5 A power switch with ESD protection IC1702 (TPD3S014), switched by PRTPWR2 of the hub, C1713 (150 uF) on VBUS, R1706 and R1707 (0R) in the data lines (#41)
- Add the UART header X1801 (not assembled) for the ESP32-C3 M1801 (#41)
- Add LED drivers Q1001, Q1101, Q1201, Q1301 and Q1801 (BSS138) for the status LEDs of the radio modules and the ESP32-C3: the LEDs no longer load the reset and enable lines (#41)
- Add the inverter Q701 (BSS138) for PowerMux-Status, the ST output of IC703 is 5 V (#41)
- Add the USB 2.0 hub IC1701 (USB2514BT, 4 ports) on USB_2 of the SoM on the new USB sheet: RS485 on port 1, USB-A port on port 2, LoRa on port 3, ESP32-C3 on port 4, only port 1 non-removable, battery charging disabled (#9)
- Add an RS485 port X1405 with the USB-UART IC1406 (FT230XQ) on port 1 of the hub, the transceiver IC1407 (THVD1400D), the TVS diode D1402 (SM712) and a switchable 120 Ohm termination (JP1402) (#9)
- Add the ESP32-C3 module M1801 (ESP32-C3-WROOM-02U-N4) as ESP-NOW bridge on port 4 of the hub, ESP-Enable on P2 of the GPIO expander IC902 (#9)
- Add the surge protection IC601 (TVS1800DRVR) on the DC input: hot plugging a 12 V adapter causes spikes above 30 V, the absolute maximum of the TPS2121 IC602 is 24 V (#41)
- Add the reverse polarity protection Q601 (P-channel MOSFET DMP4015SK3Q-13) with the gate resistor R612 (10k) between the DC jack X601 and IC601: with a reversed adapter the TVS diode IC601 shorted the input (#41)
- Add the global 3.3 V buck converter IC704 (SY21113IADC, 3 A, synchronous) on the Power sheet for the radio modules and the USB hub: inductor L703 (4.7 uH, SRP5030T-4R7M like L701), feedback divider R721/R722 (100k/22k1) with the feedforward capacitor C726 (100 pF) for 3.31 V (#41)
- Add the second PoE bridge rectifier D1605 to D1608 for the second pair set and the TVS diode D1609 (SMAJ58A) on the input of the PoE module M1601, bridge rectifiers with 100 V diodes B2100A-13-F instead of SS36 (#41)
- Add the dimensions of the PCB (204 mm x 150 mm) to the layout on User.6 (#45)
- Add the 3D print project of the enclosure and the STEP models of its four parts: bottom, lid, front panel and rear panel (#45)
- Add the reset button SW902 (C&K KMR221GLFS, not assembled) from RUN_PG (pin 92) of the CM4 M901 to GND, left of the CM4: resets only the processor, the supplies stay on (#44)

**Changed:**

- Renumber the references of the schematic and the layout, the entries of #41 use the new references (#41)
- Replace the obsolete I/O expander IC1404 PCF8574ATS with PCF8574APWR, same pinout and I2C address, footprint TSSOP-20 (#41)
- Replace expensive passive parts, LEDs and D1401 with standard types of the same value and package to reduce the assembly costs: 10 uF CL21A106KAYNNNE (X5R instead of X6S), 22 uF CL21A226MAYNNNE, 2.2 uF CL21B225KAFNNNE, 470 nF CL21B474KBFNNNE, 50 V capacitors of KYOCERA AVX, 1 % resistors of the YAGEO RC series (R719 AR0805FR-0718K7L), LEDs LTST-C170KSKT and LTST-C170KRKT (#41)
- Replace R607 with ERJ-6CWFR010V (1 %), C1607 with CC1206KKX7RDBB102, IC802 with TPS22965NDSGR and Y1401 with Q13FC1350000212 (#41)
- Replace R1607 with RCV20101M00FKEF (1 M, 2010, 2 kV), same footprint (#41)
- Replace C1713 with TAJD157K010RNJ, footprint CP_EIA-7343-31_Kemet-D with the matching 3D model (#41)
- Replace the inductor L1501 with SRP7050TA-100M, footprint L_Bourns_SRP7028A_7.3x6.6mm (same land pattern), moved by 0.25 mm in the layout (#41)
- Replace the thermistor TH801 with TX08F103F3435ER, the NCP21XH103J03RB is not available, the temperature window of IC801 is unchanged (#41)
- Replace the inductor L701 XAL5030-472MEC with SRP5030T-4R7M, the XAL5030-472MEC is not in stock (#41)
- Replace the 1 uF capacitors C702 and C1801 with 08055C105KAT2A (50 V, X7R), the Y5V type 08053G105MAT2A loses a large part of its capacitance over temperature and voltage (#41)
- Update `docs/Calculations.xlsx`: 3.3 V loads through the buck converter IC704, charge current of 1 A, current references (#41)
- Update the GitHub Actions of the PCB pipeline to Node.js 24 and repair the caches of the 3D models and KiCost (#41)
- Unify the test points: Value ~, TP801, TP901 and TP902 excluded from the position files, TP1301 without the Config +WMBUS (KiBot stops with an error in the assembly document) (#41)
- Rename the jumpers J801 and J1801 to JP801 and JP1801, change the Value of the M.2 socket X1501 from mPCIe to NVMe, of the debug connector X1201 from DEBUG to SWD and the text size of X1402 to 0.8 mm (#41)
- Use LED901 (LED_nACT of the CM4) as Ready LED, controlled by gateway-ready-led (#41)
- Connect GPIO_VREF of the CM4 and the enable of IC704 to the 3.3 V output of the CM4: the radio modules and the hub are off when the CM4 is off (#41)
- Connect LoRa-Reset to GPIO25, AT-DET to GPIO20 and ESP-Enable to GPIO16 of the CM4 and update the Interface-Tree tables, the PCF8574 IC902 is removed (#41)
- Change the series resistors of the status LEDs R903, R1001, R1101, R1201, R1202, R1303 and R1801 to 470R (#41)
- Change R906 to 0R and rename SW901 to Power (GLOBAL_EN) (#41)
- Exclude the not assembled parts from the position files and set R908 (nRPIBOOT) to DNP, the CM4 boots from the eMMC (#41)
- Set the revision to 2.0.0_Dev and update the sheet names of the title page (#41)
- Consolidate parts: C1504 100n instead of 68n, R1202 CR0805-JW-680ELF like the other 68R, order data of R906 (#41)
- Update the tables of the Interface-Tree sheet to the CM4: pins, I2C addresses and interfaces (#41)
- Update the block diagram (`docs/IoT-Gateway.drawio` and the Block Diagram sheet) to the CM4: power path with the input and power multiplexers, the battery and the global 3.3 V buck IC704, radio modules, USB hub with its ports, NVMe and the I2C devices (#41)
- Make wM-Bus an assembly option: all parts of the wM-Bus sheet have the Config +WMBUS, R1803, R1804 and C1802 of the ESP sheet no longer (#41)
- Replace the Verdin iMX8MM X902 with the Raspberry Pi CM4 M901 from the SoM sheet of the Paco mainboard: Thread on UART2 (GPIO0 to GPIO3), Zigbee on UART4 (GPIO8, GPIO9), wM-Bus on UART5 (GPIO12, GPIO13), console on GPIO14 and GPIO15, I2C on SDA0 and SCL0, USB of the CM4 to the hub IC1701, resistors in 0805. The power enables, ESP32-C3, GPIO header, ADC and AT-DET are not connected yet (GPIO expander) (#41)
- Replace the Battery sheet with the battery circuit of the Paco mainboard: pull-ups to +3V3, all resistors and capacitors in 0805, references of the parts with the same function kept from the layout (#41)
- Replace the NVMe sheet with the PCIe sheet of the Paco mainboard without the ESD protection on the PCIe lanes, ~{CLKREQ} of the SSD on PCIe.~{CLK-REQ}, all resistors and capacitors in 0805, references of the parts with the same function kept from the layout (#41)
- Change R708 from 24k9 to 24k: the LM62460 IC701 supplies 5.17 V, so the CM4 gets at least 4.75 V at 4.45 A through IC703 (#41)
- Change R719 from 23k2 to 18k7: current limit of IC703 5.2 A typical, 4.7 A minimum, above the worst case of 4.45 A on +5V (#41)
- Change R605 from 33k to 23k2: current limit of IC602 4.35 A typical, 3.85 A minimum, above the worst case input current of 3.74 A at 12 V (#41)
- Replace the 0402 resistor R1401 and capacitor C1401 of the RTC with 0805 parts (RT0805FRE13100KL, 08055C104K4Z4A) (#41)
- Replace the 0402 parts of the USB hub and the RS485 port with 0805 parts (#9)
- Update the SoM pin table on the Interface - Tree sheet (#9)
- Replace the 10 uF capacitors with KGM21FS61E106KU (25 V, X6S) (#16)
- Replace the 470 nF capacitors C705 and C706 with KAF21KR71H474MU (#17)
- Replace the 10 uH inductor L1501 with 744314101 (#18)
- Replace the LDOs IC703, IC1001, IC1101, IC1201 and IC1301 with TLV75733PDYDR (#19)
- Replace the level shifter IC1403 with TXS0108EPWR (#20)
- Replace R705, R806, R1002, R1104, R1202 and R1302 with the ELF variants (#21)
- Replace R803 and R902 with 1 % resistors (#22)
- Replace R807 with AC0805FR-0722K6L (#23)
- Change the solder mask to green and the silkscreen to white (#45)
- Set the origin of the STEP file to the center of the board (#45)
- Replace R719 with RC0805FR-0718K7L and Y1401 with ABS07-32.768KHZ-7-T (7 pF), the previous parts are out of stock at PCBWay (#45)

**Fixed:**

- Increase the clearance between the copper ring and the hole of the SMD spacers H907, H908, H911, H912, H1001, H1002 and H1502 to 0.15 mm with the footprints Wuerth:9774015151 and Wuerth:9774025151, fixes the hole clearance DRC errors (#41)
- Output capacitor C1601 of the PoE module has a rated voltage of 6.3 V on the 12 V output: replaced by EEE-FN1E471UP (470 uF, 25 V), footprint CP_Elec_8x10.5 (#41)
- Battery protection IC804 trips while charging: R803 changed from 18k to 40k2, the charge current is 1 A instead of 2.2 A (#41)
- IC701 runs at 400 kHz, L702 (2.2 uH) is too small for this frequency: RT connected to GND for 2.2 MHz (#41)
- HS_IND of the USB hub IC1701 shorted to GND: the strap CFG_SEL1 uses the pull-down R1708 (#41)
- RS485 driver IC1405 undefined until the FT230XQ is configured: pull-down R1408 on DE and ~{RE} (#41)
- SSD-Power-Enable below the threshold of IC1501 during the boot: R1501 changed from 100k to 10k (#41)
- AT-DET reports PoE+ on boards without PoE: pull-up R1604 always fitted (#41)
- Missing 3D models of IC801, IC802, IC803, IC1601 and Y1701: footprints with the same pads from the own libraries (#41)
- Wrong or missing Mouser numbers of C809, C1602, C1603, R901, R904, R905, R1402, R1403, R1406, R1407 and R1603 (#41)
- Value of IC603 (INA219BxD) and IC804 (BQ29704) changed to the type in the order data, the light pipes have a Value, MP901 and MP902 are in the position file (#41)
- Unify the description, the datasheet and the order data of identical parts, R1501 uses the same 10k as the other resistors, the CM4 M901 and the antennas are marked as Enclosed (#41)
- Link the spacers H907, H908, H911, H912, H1001, H1002 and H1502 to the KiCad footprints of the library Mounting_Wuerth (#41)
- Correct the design notes of the power sheets and the battery protection table, add the rail table to the Power - Topology sheet (#41)
- PoE detection: AT-DET opto IC1601 with the series resistor R1603 27k (1206) of the Ag5400 datasheet and R1604 10k, bridge rectifier outputs on PoE-P and PoE-N (#41)
- Footprint of BAT1401 changed to Keystone 3030TR, VDDH of M1201 connected to +3V3 (#41)
- Symbol and footprint of the USB hub IC1701 missing in the libraries: USB2514BT added to Microchip, SQFN-36 footprint added to Package_QFN (#41)
- ERC errors on the PCIe lanes: the M.2 socket X1501 uses Connector_Kampi:Bus_M.2_Socket_M with the pin types of the module side, the symbols of M901 and the mechanical parts are updated from the library (#41)
- Component type of the light pipes MP901 to MP1801 changed to through_hole and of the BT40E M1201 to smd like in the library, M1201 was missing in the position files (#41)
- R1604 and R1603 reset by Update Symbols from Library: R1604 linked to the Part-DB part CR0805-FX-1002ELF, R1603 (27k, 1206) uses the generic symbol Device:R (#41)
- LoRa concentrator M1001 listed as second LED SM0805YC in the BoM: Value LoRa changed to RAK5146-220 and order data added (#41)
- Mouser part number of C1701 and C1702 corrected (#41)
- Order data of the Zigbee module M1101 added (RF-BM-2652P2I with antenna connector) (#41)
- Order data of the wM-Bus module M1301 (404922 with u.FL connector) and of the input parts IC601, R603 and R604 added (#41)
- DC jack has no priority over PoE, the TPS2121 IC602 ran in VCOMP mode with PR1 and CP2 at GND: divider R603 / R604 (82k5 / 10k) from IN1 to PR1, the DC jack has priority above 9.8 V typical (#31)
- C1301, C1302 and Q1301 fitted without the wM-Bus module: assembly option +WMBUS added (#41)
- KiBot crashes in the assembly document: the component count uses the filter exclude_mechanical, the internal filter \_mechanical also excludes the DNP parts that are not in the BoM and the position files (#41)
- Layout: Verdin power button SW902 removed, the corner mounting holes H901 to H904 have own references and symbols on the SoM sheet (#41)
- Turn on the battery protection IC804 after the cell is connected: Q803 pulls V- to BAT- through R813 on a pulse of Battery-Wake (#12)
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
- Replace the headers X1401 (I2C) and X1403 (RS485) with the Phoenix Contact MSTBA 2,5/4-G-5,08 (1757268) without screw flange (#45)
- Move the via of the D1501 cathode net and refill the zones (#45)
- Add the missing Mouser number of the crystal Y1401 (#45)

**Removed:**

- Remove the divider R611/R612 and the ADC bus: the INA219 IC602 measures V_In (#41)
- Remove the LDOs IC1001, IC1101, IC1201, IC1301 and IC1801 of the radio modules and their power enables on P3 to P7 of IC902: the modules are powered by IC704 and controlled through their reset lines (#41)
- Remove docs/pinout-config.xml, the pin configuration of the Verdin module (#41)
- Remove the external USB-C OTG port X1701 with the TUSB320 IC1703, USB-INT and the OTG bus: the CM4 has a single USB 2.0 port, it is used for the hub IC1701, the eMMC is programmed on the CM4 IO Board (#41)
- Remove the CAN bus: transceiver IC1405, connector X1404, termination JP1401, common-mode choke FL1401, ESD protection D1401, R1410, C1406 and C1409 (#41)
- Remove the level shifter IC1502 (74LVC1G07) of ~{PERST} and the connection of ~{CTRL_WAKE1_MICO} to the SSD (#41)
- Remove the second I2C port, its connector X1405 is used for RS485 (#9)
- Remove the unused simulation fields Sim.Pins and Sim.Type from the symbols (#45)
- Remove the single page PDFs from the generated outputs (#45)

## [1.0.0] - 2026-10-30

**Added:**

- Initial release

[unreleased]: https://github.com/Kampi/IoT-Gateway/compare/2.0.0...HEAD
[2.0.0]: https://github.com/Kampi/IoT-Gateway/compare/b36e82bef816c275af5a05d7221b4feb519f9760...2.0.0
[1.0.0]: https://github.com/Kampi/IoT-Gateway/compare/2c87805c7de60d0e1c24a89913d6d8fa62eba933...b36e82bef816c275af5a05d7221b4feb519f9760
