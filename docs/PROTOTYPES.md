# Prototype tiers

Five builds share one firmware codebase and one signature database (299 signatures from four upstream
projects, see `firmware/signatures/`); the four with a case share one case generator
(`hardware/case/case.py --tier ...`). Each tier adds hardware on top of the one before it. The first, the
Dongle, is the bare board on a phone's USB-C port: the phone is its battery, screen, speaker and GPS.

| | **Dongle** | **Mini** | **Logger** | **Pro** | **Sweep** |
|---|---|---|---|---|---|
| Parts cost (Nov 2026 Amazon prices) | ~$13 (+ a USB-C cable) | ~$21 | ~$55 | ~$74 (+ speaker, Rayhunter $20-30) | ~$121 (+ speaker, Rayhunter) |
| Boards | 1x XIAO ESP32-C5, on an Android phone | 1x XIAO ESP32-C5 | 1x FireBeetle 2 ESP32-C5-U (battery plug on the board) | FireBeetle C5 scanner + XIAO C3 bridge | FireBeetle C5 scanner + XIAO C3 bridge |
| Wi-Fi bands | 2.4 + 5 GHz | 2.4 + 5 GHz | 2.4 + 5 GHz | 2.4 + 5 GHz | 2.4 + 5 GHz |
| Radio scheduling | Wi-Fi/BLE time-shared | Wi-Fi/BLE time-shared | Wi-Fi/BLE time-shared | Wi-Fi and BLE full-time on separate boards | same |
| Signature database | full | full | full | full | full |
| Tracker follow alerts | yes | yes | yes | yes | yes |
| Output | board's own light; sound, vibration and live list on the phone | 1 color LED + buzzer | screen, 3 LEDs, buzzer | screen, 3 LEDs, spoken alerts | same |
| GPS-tagged SD log | no SD (~4 MB ring in flash, like the Mini); the phone's location and time while its viewer page is open | no (~4 MB ring in flash, USB export) | yes | yes | yes |
| Encrypted upload, public map | no | no | no (pull SD card) | yes | yes |
| Rayhunter (cell-site simulators) | no | no | no | yes, separate hotspot | yes |
| Infrared illuminator sensor | no | no | no | yes | yes |
| Lens finder (red LED ring) | no | no | no | yes | yes |
| Sweep mode: 1 MHz-8 GHz RF power | no | no | no | no | yes |
| Sub-GHz (315/433/868/915 MHz) | no | no | no | no | yes |
| Ultrasonic beacon mic | no | no | no | no | yes |
| Case (outside, mm) | 60 x 22.2 x 14.5, screw-on antenna on the end | 49 x 43 x 18 | 85 x 58 x 29 | 118 x 66 x 40 (88 x 66 x 32 with a 20 mm speaker) | 126 x 70 x 45 (96 x 70 x 34 with a 20 mm speaker) |

**Who each is for.** Dongle: trying the project for the price of one board, with the phone you already
carry. Mini: hand out at trainings, leave in a car. Logger: one person building a camera map
without a server. Pro: the full field tool behind the funding writeup. Sweep: checking a car or room for
transmitters, and research.

## What each tier can and cannot detect

- **All tiers:** Flock cameras, Raven sensors and Penguin batteries; other ALPR vendors (Motorola/Vigilant,
  Genetec, Jenoptik, Kapsch, ELSAG, Neology, Redflex and others); Axon and other body cameras; police radios,
  radar, lightbars and vehicle docks; Fusus hubs; roadside Bluetooth sensors; camera vendors (Axis,
  Hikvision, Dahua, Verkada, Avigilon and others); smart glasses; AirTag, SmartTag, Tile, Chipolo and Google
  Find Hub trackers following you; drone Remote ID; card-skimmer Bluetooth modules. On 2.4 and 5 GHz.
- **Dongle, Mini and Logger** time-share one radio between Wi-Fi and Bluetooth, so they can miss short
  transmissions (for example, passing a camera at speed).
- **The Dongle** needs an Android phone with Chrome (WebUSB); no iPhone browser can talk to USB
  devices. The phone's viewer page has to stay open and on screen: behind a locked screen the board keeps
  listening and logging, but there is no sound and no location. Not yet tried on a real phone.
- **No tier** detects: wired cameras with no infrared illuminator, cellular-only devices outside sweep mode,
  drones without Remote ID, or anything processed after collection (face recognition on recorded video).
- **Cell-site simulators** need the separate Rayhunter hotspot (Pro and Sweep only).
- **Sweep mode** says that something nearby is transmitting and roughly how strongly; it cannot say what.
  Trackers that report every few minutes are easy to miss.

## Case options
- The Dongle's case is its own small generator, `python hardware/case/dongle.py`: a snug two-part stick with a
  hole in the end wall for a U.FL-to-SMA pigtail (the only version: the board has no antenna of its own).
  `--squeeze <mm>` sets how hard its crush ribs and lid ridges grip the board (default 0.1), `--fit <mm>` the
  plain gap to the side walls, `--snap` a snap-fit lid with no screws (`_snap` files, PETG only), `--slide` a sliding lid with no screws
  that is safe in PLA (`_slide` files; `--slide-gap <mm>` loosens or tightens it). The options below are for
  the other models.
- `--speaker <21-50> --speaker-depth <mm>` (Pro/Sweep): large speaker at the +X end; case +20 mm in X
  (+1 mm per mm over 40), and as tall as the speaker needs to clear what is under it. Ready-made files:
  `--speaker 50 --speaker-depth 20` (XLY), Pro 118 x 66 x 40, Sweep 126 x 70 x 45.
- Logger, Pro and Sweep: the switch cable's in-line switch sits on the shelf against the wall, its button in a
  round hole (`PSW_HOLE`; the switch's size in `PARTS["pswitch"]` is a guess until someone measures one).
- `--sma` (any tier): hole for a U.FL -> SMA bulkhead pigtail and an external scanner antenna.
- `python hardware/case/render.py --speaker 50 --speaker-depth 20 --sma` renders the lineup with both.
- Every part has a printed holder, sized from nominal part dimensions (`PARTS` in `case.py`): measure
  yours, run `python hardware/case/case.py --check`, then print. Placement diagrams:
  `hardware/case/render/<tier>_layout.png` (`python hardware/case/layout.py`). Build steps per tier: docs/assembly/.

## Bills of materials

Prices are what the prototype parts cost on Amazon in November 2026, before tax (`hardware/BOM.csv` has the pack
prices). Per-unit cost divides each multi-pack across its pieces, so building a single unit costs more out of
pocket. Tier totals include a microSD card (~$6), screws and ~$1 of PETG; the microSD, PETG, Rayhunter and XLY
speaker prices are estimates (owned).

### Dongle (~$13)
| Part | Qty | ~Unit $ | Notes |
|---|---|---|---|
| Seeed XIAO ESP32-C5 | 1 | 8.33 | nothing soldered to it; clip on the antenna it comes with. Firmware `dongle` uses the board's own light and BOOT button |
| USB-C to USB-C data cable or plug-to-plug adapter | 1 | ~5 (estimate) | not in the total: most people own one. Must carry data |
| U.FL (MHF1) to SMA bulkhead pigtail, 10 cm | 1 | 1.56 | the board has no antenna of its own; not MHF4 |
| SMA antenna, 2.4 + 5 GHz | 1 | 2.87 | match SMA vs RP-SMA to the pigtail |
| Case: 4 x M2x8 self-tapping screws, ~6 g PETG (no screws with the `--slide` or `--snap` lid) | | ~0.25 | `hardware/case/dongle.py` |

### Mini (~$21)

**Archived (2026-11-18).** The Dongle replaced the Mini as the one-board model. This tier is kept for reference and still builds (`pio run -e mini`), but the website no longer offers the Mini: no guide page, no firmware on the setup page, no case on the case page.
| Part | Qty | ~Unit $ | Notes |
|---|---|---|---|
| Seeed XIAO ESP32-C5 | 1 | 8.33 | dual-band Wi-Fi 6 + BLE 5; same footprint/pinout as other XIAOs. Ships with a 2.4 GHz-only antenna: add a dual-band U.FL antenna (~$3-5) for good 5 GHz coverage |
| WS2812 5050 LED | 1 | 1.40 | |
| Passive buzzer (9 mm) | 1 | 0.30 | |
| 503035 500 mAh LiPo | 1 | 9.29 | ~2 h (estimate); omit and run from USB for ~$11 total |
| SS12D00 slide switch | 1 | 0.25 | |

### Logger (~$55 with microSD card)
Every battery tier uses a scanner board with the battery plug and charger on it, so nothing is soldered to
battery pads (2026-11-19). Parts (the Mini list, with these changes):
| Part | Qty | ~Unit $ | Notes |
|---|---|---|---|
| DFRobot FireBeetle 2 ESP32-C5-U (DFR1287) | 1 | 7.40 | replaces the XIAO ESP32-C5: same chip, PH2.0 battery plug + charger + 2 A 3.3 V regulator, battery voltage on IO1, U.FL jack (ships with a 2.4 GHz antenna: fit a dual-band one). 25.4 x 60 mm. dfrobot.com, shipping extra |
| 503450 1000 mAh LiPo | 1 | 7.99 | instead of the Mini's 503035. Must end in a JST-PH 2.0 plug wired like the FireBeetle's socket: check with a meter |
| JST-PH switch cable (Adafruit 3064) | 1 | 2.95 | replaces the SS12D00 slide switch: on/off with no soldering |
| Beitian BE-180 GPS | 1 | 20 | verify default baud (9600 vs 38400) |
| SSD1306 0.96" OLED | 1 | 3.33 | |
| Mini microSD SPI module (3.3 V) | 1 | 1.17 | + microSD card (~6) |
| WS2812 LEDs | +2 | 1.40 | 3 total |
| 7 mm panel button | 1 | 0.70 | mute |

### Pro (~$74 + speaker + Rayhunter)
Logger without the buzzer and mute button, plus:
| Part | Qty | ~Unit $ | Notes |
|---|---|---|---|
| Seeed XIAO ESP32-C3 | 1 | 9.90 | bridge: BLE full-time, Rayhunter link, audio, upload. Powered from the scanner's 3V3 pin through a jumper plug (pull it off before plugging USB into the bridge); its BAT pads stay empty |
| MAX98357A I2S amp + large speaker | 1 | 3.44 + speaker | replaces the buzzer. Standard build: XLY 4 Ohm 3 W, 50 mm x ~20 mm deep (owned), in the `--speaker 50 --speaker-depth 20` case; a 20 mm 8 Ohm speaker (~$1.90) fits the shorter case |
| ADS1115 16-bit ADC | 1 | 3.96 | I2C on the C3; ch0 = IR sensor (ch1 used in Sweep) |
| IR photodiode with daylight filter (e.g. SFH 203 FA / BPV10NF class) + resistor | 1 | 1.91 | infrared illuminator detection |
| Lens finder: 6 red LEDs, resistors, 7 mm momentary panel button | 1 set | 0.80 | hard-wired to the scanner's 3V3, no GPIO; button in the -X wall hole |
| Rayhunter hotspot (Orbic RC400L or supported) | 1 | 20-30 | separate device |

### Sweep (~$121 + speaker + Rayhunter)
Pro, plus:
| Part | Qty | ~Unit $ | Notes |
|---|---|---|---|
| AD8318 1 MHz-8 GHz log detector module | 1 | 27.68 | needs 5 V and ~70 mA: powered only in sweep mode |
| MT3608 boost converter + P-MOSFET load switch | 1 | 1.89 | 3.3 V (scanner's 3V3) -> 5 V, switched by the C3. MOSFET: AO3407/AO3407A; with the source at 3.3 V the gate swings 0 / -3.3 V, so the AO3401 works too |
| Wideband SMA antenna (700 MHz-6 GHz) | 1 | 5 | |
| Resistor divider for AD8318 output | 1 | 0.10 | its output reaches ~4.9 V; ADS1115 at 3.3 V must stay below VDD |
| CC1101 sub-GHz module (SPI) | 1 | 8.99 | listen-only RSSI sweeps; never transmits |
| INMP441 I2S MEMS microphone | 1 | 3.33 | near-ultrasonic beacons (18-20 kHz) |
| Sweep-mode button | 1 | 0.70 | parallel to C3 BOOT button |

## Pin plans

`firmware/src/scanner/pins.h` is the source of truth.

**FireBeetle 2 ESP32-C5-U (Logger, Pro and Sweep scanner), printed labels.** Board-owned: IO0 switches the
left-hand "3V3" (3V3_C, off by default: don't use it), IO1 reads the battery, IO15 = D13 = onboard LED,
IO28 = D9 = BOOT. Strapping pins on its header: D3 (IO26), D6 (IO27), D9 (IO28): left free; D11 (IO7, JTAG
source, must not float): SD CS, held high by the module's pull-up; MI (IO25): SD MISO. Everything is powered
from the right-hand, always-on 3V3 pin.
- Logger: D2 buzzer, A2 button, D12 LED data, D11 SD CS, SDA/SCL OLED, TX/RX GPS, SCK/MI/MO SPI.
- Pro scanner: A3/A4 link TX/RX to the C3 (D7/D6), D12 LED data, D11 SD CS, SDA/SCL OLED, TX/RX GPS, SCK/MI/MO SPI.
- Sweep scanner: as Pro, but D2 is CC1101 CS on the shared SPI bus (the LEDs are on the C3).

**XIAO D0-D10 plans.** C5 strapping pins on the XIAO header: D2 (GPIO25, SDIO edge) and D3 (GPIO7, JTAG
source; must not float at reset). Boot mode is GPIO28, the on-board BOOT button.
- Mini (C5): D0 buzzer, D1 button (optional), D4 LED data. D2/D3 (strapping) and everything else free.
- Pro scanner on a XIAO ESP32-S3 (`pro_scanner_s3`) and the carrier board draft: D0/D1 link to C3, D2 LED
  data (Sweep: CC1101 CS), D3 SD CS, D4/D5 OLED, D6/D7 GPS, D8/D9/D10 SPI. Battery on the pads.

**Pro**
- Bridge C3 (7/11): D6/D7 link, D1/D2/D3 I2S BCLK/LRC/DIN, D4/D5 I2C (ADS1115).

**Sweep**
- Bridge C3 (11/11): D6/D7 link, D1/D2 I2S BCLK/WS (shared by amp and mic), D3 amp DIN, D10 mic SD,
  D4/D5 I2C (ADS1115: ch0 IR, ch1 AD8318), D0 LED data, D8 RF-detector power switch (P-MOSFET, idle high),
  D9 sweep button (the C3's BOOT pin: input with pull-up only).

## Build order
Step-by-step assembly for each tier: [ASSEMBLY.md](ASSEMBLY.md).
1. Mini first: it exercises the signature database and both radios with almost no wiring.
2. Logger: adds GPS, SD and screen; test the log format and `tools/spy.py` (validate, convert, viewer) against real data.
3. Pro: the two-board design, a FireBeetle C5 scanner + a XIAO C3 bridge on one battery.
4. Sweep: build last; the AD8318 and CC1101 each need bench calibration.
5. Only after hand-built Sweeps work: a shared Pro/Sweep carrier board for larger runs
   ([CARRIER_BOARD.md](CARRIER_BOARD.md): netlist and floorplan in `hardware/pcb/carrier/`, no layout yet).

## Firmware status
Signature matching is implemented and unit-tested on the host (`tools/test_signatures.cpp`, 21 tests).
Board firmware is not yet compiled or run on hardware; see CLAUDE.md "Status".
