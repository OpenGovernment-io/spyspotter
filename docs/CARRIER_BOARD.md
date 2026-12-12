# Pro/Sweep carrier board (design, revision A draft)

Status: **designed as a checked netlist and a floorplan. No KiCad files, nothing ordered, nothing built.**

> **Board change, 2026-11-19.** The hand-built Logger, Pro and Sweep now use a DFRobot FireBeetle 2 ESP32-C5-U as
> the scanner (battery plug and charger on the board, so nothing is soldered to battery pads), and the C3 bridge is
> fed from its 3V3. This draft still carries a XIAO ESP32-C5 and follows the XIAO pin plan (the `BOARD_XIAO` side of
> `pins.h`, which `carrier.py` reads). A carrier would have its own battery connector and charger, so it does not
> need the FireBeetle, but decide before the KiCad work whether it keeps the XIAO (smaller) or takes the FireBeetle
> (same parts as the hand builds), and update `carrier.py`, the firmware env and this page together.
The design lives in [`hardware/pcb/carrier/carrier.py`](../hardware/pcb/carrier/carrier.py): every part,
pin and net, which tier each part is fitted on, and where it sits. That script checks the design against
the firmware's pin plan (`pins.h`, `bridge/main.cpp`) and a set of electrical rules, and writes:

- [`bom.csv`](../hardware/pcb/carrier/bom.csv): every footprint, with the tier it is fitted on;
- [`nets.csv`](../hardware/pcb/carrier/nets.csv): every net and the pins on it;
- [`floorplan.png`](../hardware/pcb/carrier/floorplan.png): where the parts go.

```
python hardware/pcb/carrier/carrier.py --check     # rules only
python hardware/pcb/carrier/carrier.py             # check, then write the three files
python -m unittest tools/tests/test_carrier.py     # CI runs this with the other Python tests
```

Don't order boards until the conditions in "When to order" hold. Part sizes in the floorplan are nominal,
part numbers are classes of part and not checked for stock, and prices are estimates.

![Floorplan of the main and face boards](../hardware/pcb/carrier/floorplan.png)

## Goal

Replace most of the hand-wiring in Pro and Sweep with one design: two boards on one panel, populated
differently for each tier, with room left for the parts in [HARDWARE_UPGRADES.md](HARDWARE_UPGRADES.md).

- **Assembly time:** from roughly 2-3 h of point-to-point wiring per Sweep to about 30 min.
- **Wiring errors:** both XIAOs use all 11 pins on a Sweep and three buses are shared. Fixed traces remove
  most mis-wiring.
- **Out of scope:** the Mini, and for now the Logger (it could reuse both boards with only the scanner fitted).

**The hand-wired build stays.** The board is a second way to build a Pro or Sweep, not a replacement. The
assembly guides, the stock cases (`case.py` without `--pcb`, and their STLs) and the firmware's pin plan keep
working for hand-built units, and one firmware image runs on both. Nothing here may remove or change the
hand-wired path; a change that only the board needs goes behind `--pcb` or a jumper.

Hard rule 1 still applies. The board adds no transmit path: the CC1101's GDO pins are unconnected, and there
is no PA or antenna switch. `carrier.py --check` fails if a GDO pin gets a net.

## Two boards, one outline

Both boards are 70 x 52 mm. That fits the smallest case they go in (Pro with a 20 mm speaker, 72 x 54 mm
inside) and so every Pro and Sweep case. Corners are notched for the lid-screw bosses. Both have a 10 mm hole
at the same spot for the lens finder's sight tube.

| Board | Sits | Carries |
|---|---|---|
| **Main** | on the ledge, in place of the printed shelf | both XIAOs, microSD socket, power switch, mode button, battery connector, amplifier and speaker connector, RF-detector power, CC1101 slot, add-on footprints |
| **Face** | under the lid | 3 LEDs, OLED header, GPS pads, IR photodiode, ADC and its dividers, microphone, lens-finder LEDs |

Changes from the first draft of this spec, and why:

| Change | Reason |
|---|---|
| Amplifier moved to the main board | A 4 ohm speaker draws about 1 A at peaks. That is too much for two contacts of a 0.5 mm flat cable. The speaker already connects by a lead. |
| GPS moved to the face board | It did not fit on the main board next to the CC1101 slot, and under the lid is the best place for the patch: facing up, away from both XIAOs and the boost converter. |
| RF power keeps today's polarity (D8 HIGH = off) | See "RF detector power". No firmware change, and the AD8318 no longer powers up during boot. |
| Power switch and mode button on the USB edge | The board is narrower than the Sweep case, so a switch on the far edge would not reach the wall. All controls are now on one wall. |
| Face cable 16 -> 24 ways | GPS, two spare signals, and more grounds between the clocks and the analog line. |
| Reverse-battery MOSFET | JST-PH LiPo polarity is not standard. A reversed cell would destroy both XIAOs. |

## What is fitted on each tier

| Function | Part | Board | Pro | Sweep |
|---|---|---|---|---|
| Scanner, bridge | XIAO ESP32-C5 and C3, surface-mounted (bottom BAT pads soldered) | main | yes | yes |
| SD | push-push microSD socket, 10 k pull-up on CS | main | yes | yes |
| Power | JST-PH 2 battery connector, reverse-polarity P-MOSFET, right-angle slide switch | main | yes | yes |
| Mode button | right-angle tact switch on C3 D9, pads for a panel button in parallel | main | yes (locate) | yes (sweep) |
| Audio | MAX98357A, speaker connector | main | yes | yes |
| Sub-GHz | 2 x 4 header for the CC1101 module | main | empty | yes |
| RF detector power | dual N-MOSFET, P-MOSFET, MT3608 with a fixed 5.0 V divider, 22 uH, SS34 | main | no | yes |
| RF detector | JST-PH 4 to the AD8318 module in the floor bay | main | no | yes |
| Lights | 3 x WS2812B, 330 ohm on the data line | face | yes | yes |
| Screen | 4-pin header for the SSD1306 module | face | yes | yes |
| GPS | 4 pads for the BE-180's lead | face | yes | yes |
| ADC | ADS1115 at 0x48: A0 IR, A1 AD8318 (halved), A2 board ID, A3 battery (halved) | face | yes | yes |
| IR sensor | through-hole photodiode, three load resistors chosen by solder jumper (470 k default, 100 k, 1 M) | face | yes | yes |
| Lens finder | 6 red LEDs + 220 ohm around the sight hole, pads for the wall button, no GPIO | face | yes | yes |
| Mic | I2S MEMS microphone, bottom port, hole in the board | face | no | yes |

A Pro is a Sweep board with the CC1101, the RF power parts and the microphone left off (72 parts fitted
instead of 89).

**Mic part:** the INMP441 may be hard to buy as a bare part. The ICS-43434 is a common alternative; confirm its
data format against `firmware/src/bridge/main.cpp` before switching.

## Pin map

Unchanged from `pins.h` and `bridge/main.cpp` on both tiers. The check reads those files, so a pin moved in
the firmware fails the test until the board follows.

**Scanner C5:** D0/D1 link, D2 CC1101 CS (Sweep) or LED data (Pro), D3 SD CS, D4/D5 I2C (OLED), D6/D7 GPS,
D8/D9/D10 SPI.

**Bridge C3:** D0 LED data (Sweep), D1/D2 I2S clocks, D3 amp data, D4/D5 I2C (ADC), D6/D7 link, D8 RF power,
D9 mode button, D10 microphone (Sweep) or vibration motor (Pro).

Two 3-pad solder jumpers cover the two places where the tiers differ:

| Jumper | Sweep | Pro (today's firmware) |
|---|---|---|
| JP1, LED data source | 1-2: bridge D0 | 2-3: scanner D2 |
| JP2, bridge D10 | 1-2: microphone | 2-3: vibration motor driver |

If the Pro firmware later moves its LEDs to the bridge as the Sweep does, a Pro uses JP1 1-2 too, and scanner
D2 becomes a free chip select for the SPI slot.

**Pull-ups, fitted on every build:**
- C5 D2 and D3 to the C5's 3V3 (strapping pins; D3 must not float).
- C3 D8 to the C3's 3V3 (must be high at boot).
- C3 D9 to the C3's 3V3. D9 goes to the button and nothing else.

The two 3V3 rails are never joined. A pull-up always goes to the rail of the XIAO that owns the signal.
The UART link has 1 k in series on each line, so a XIAO on USB can't back-power the other through its pin.

**Face cable, 24-way 0.5 mm flat cable** (J7 on the main board, J10 on the underside of the face board):

| Pin | Net | Pin | Net |
|---|---|---|---|
| 1, 2 | VBAT | 14 | C3 3V3 |
| 3 | GND | 15 | GND |
| 4 | LED data | 16 | C5 3V3 |
| 5 | GND | 17, 18 | OLED SDA, SCL (scanner bus) |
| 6, 7 | I2S BCLK, WS | 19 | GPS, C5 TX -> module RX |
| 8 | mic data | 20 | GPS, module TX -> C5 RX |
| 9 | GND | 21 | GND |
| 10 | AD8318 output (undivided) | 22, 23 | AUX1, AUX2 (spare, to the expander) |
| 11 | GND | 24 | GND |
| 12, 13 | ADC SDA, SCL (bridge bus) | | |

Flat cables come with contacts on the same side or on opposite sides, and the wrong one reverses the pin order.
Choose the connectors and the cable together, and check pin 1 reaches pin 1 before powering a board.

## RF detector power

The hand-built circuit has two weak spots (sweep.md step 3.5): the P-MOSFET's gate only reaches 3.3 V while its
source is at up to 4.2 V, so it may not turn fully off; and the gate resistor pulls the C3's D8 above its
supply.

**Board circuit:** D8 drives the first half of a dual N-MOSFET (2N7002DW), which inverts it with a 100 k
pull-up to VBAT. That node drives the second half, which pulls the P-MOSFET's gate low; another 100 k holds
the gate at VBAT. So:

- D8 HIGH (and during reset, held by its pull-up): gate at VBAT, AD8318 off.
- D8 LOW: gate at 0 V, AD8318 on.

This is the polarity the hand-built units and the firmware already use, so `PIN_RF_PWR` needs no change and
the AD8318 stays off while the C3 boots or is flashed. The P-MOSFET sees the full battery voltage on its gate,
and no node above 3.3 V touches the C3. (The first draft used one N-MOSFET, which flipped the polarity and
needed the firmware to detect the board. This costs one more transistor in the same package.)

The MT3608's EN pin is tied to its input and is not used as the switch: with the boost off, the battery still
reaches its output through the inductor and diode. Output divider: 110 k / 15 k gives 5.0 V from the 0.6 V
reference.

**Board ID:** ADS1115 A2 sits at half of the C3's 3V3 (10 k / 10 k) on revision A. Hand-built units tie A2 to
GND. The firmware does not need it for revision A; it is there so a later revision can be told apart (a
different ratio per revision). Treat anything outside 1.4-1.9 V as "not revision A".

## Room for upgrades and add-ons

Almost every pin is used, so the board adds ways in that don't need a pin. Everything in this section is a
footprint or a connector: unpopulated on revision A unless the table says "fitted", and none of it has
firmware yet unless noted.

### On every board (fitted)

| Feature | Where | Use |
|---|---|---|
| Battery voltage on ADS1115 A3 | face, 2 x 100 k | The low-battery warning firmware 0.6.0 left out. Draws about 20 uA, only with the switch on. Needs firmware: read it once a minute, add it to `status`. |
| Qwiic socket, scanner bus (QW1) | main | Any 3.3 V I2C part the scanner should read. |
| Qwiic socket, bridge bus (QW2, QW3) | main and face | QW3 is under the lid for a sensor that has to look out, such as the MLX90640 thermal sensor. |
| Mode button on a Pro | main | Gives the Pro a locate-mode button (C3 D9 is free on a Pro). Needs firmware: send `LOCBTN` as the Sweep does. |
| LED chain-out pads | face | More LEDs, or an indicator on a lead, after the third LED. |
| Break-off tab | face, 22 x 25 mm | Snapped off for the 20 mm speaker (it sits there). With the 50 mm speaker it stays, as a prototyping area with the aux pads. |

### Footprints for planned parts

| Part | Bus, address | Notes |
|---|---|---|
| Accelerometer, LIS3DH (U3) | scanner, 0x19 | Polled: no interrupt pin. Sleep when still, indoor "I was moving" for the tracker gate. |
| Real-time clock, RV-3028-C7 class (U4) | scanner, 0x52 | Its backup input is fed from the battery ahead of the power switch through 1 k, so it keeps time with the device off and needs no coin cell. Check the part's backup-switchover setting in its datasheet. |
| GPIO expander, PCA9534 class (U5) | bridge, 0x20 | Eight slow pins for the bridge, which has none free on a Sweep. P0 can drive the vibration motor (0 ohm link R13), P1/P2 go to the face board as AUX1/AUX2, P3-P7 go to the add-on header. |
| Vibration motor driver (Q4, D4, M1) | C3 D10 on a Pro, expander P0 on a Sweep | Firmware 0.6.0 has `vibrate` on D10 already. The Sweep route needs expander firmware. |
| MISO buffer, 74LVC1G125 (U9) | scanner SPI | Some SD cards don't release the shared data-out line when deselected, which would block the CC1101. Fit it (and remove R11) only if hand-built Sweeps show the problem. |
| Charge-in pads + diode (J15, D2) | C5 5 V pin | 5 V from dock contacts or a Qi receiver coil, charging through the C5's own charger. The diode stops USB power feeding back. |

Addresses already taken: scanner bus 0x3C (OLED); bridge bus 0x48 (ADC). `carrier.py` keeps the list and fails
on a clash. Suggested Qwiic parts that fit: MLX90640 (0x33), MAX17048 fuel gauge (0x36).

### Connectors for things not thought of yet

- **Add-on header (J8, 2 x 6, 1.27 mm):** VBAT, GND, C3 3V3, the switched 5 V rail, the bridge I2C bus and five
  expander pins. The 5 V rail is only on in sweep mode and is sized for the AD8318 (about 70 mA): measure
  before hanging more on it.
- **SPI slot (J4):** empty on a Pro. Fitting a CC1101 there gives a Pro sub-GHz listening once the firmware
  allows it (`HAS_SUBGHZ` is Sweep-only today), with JP1 at 1-2 and the LEDs on the bridge.
- **Link tap (TP1):** ground and both link lines, for watching the scanner-bridge traffic with a USB-serial
  adapter. Listen only: don't drive the lines.

Not on the board, on purpose: anything that transmits, a secure element, an SDR
([HARDWARE_UPGRADES.md](HARDWARE_UPGRADES.md) "Not planned").

## Power and charging

- Battery -> reverse-polarity MOSFET -> slide switch -> VBAT. VBAT feeds both XIAOs' BAT pads, the amplifier,
  the LEDs, the lens finder and the RF power switch.
- Charge through the scanner's USB-C (or the charge-in pads).
- Both XIAOs are surface-mounted so their bottom BAT pads reach the board: reflow by the assembler or hot air
  at home.

**Open question:** with both BAT pads on one cell, plugging USB into the bridge puts two chargers on the cell.
Read both XIAO schematics before ordering. Feeding the C3 through a diode instead is not an option: the drop
would brown it out well before the cell is empty.

## Mechanical

- **Main board:** USB-C of both XIAOs flush with the -Y wall at 14.4 and 33 mm from the -X wall, where they
  are in today's cases. microSD at the -X edge. Slide switch and mode button on the -Y edge, right of the
  XIAOs. Notches for the battery lead and the AD8318 lead.
- **Face board:** LEDs, photodiode, OLED and lens ring near today's Pro lid positions; GPS beside the lens
  ring; connector for the cable on the underside.
- **Keep-outs:** nothing tall within 2 mm of the antenna end of each XIAO (the U.FL leads leave there); no
  ground pour under the CC1101's antenna; GPS patch facing the lid.
- **Not checked yet:** heights. The CC1101 on its header, the GPS under the lid and the parts between the two
  boards have to clear each other in the Pro's 28 mm interior. That needs the case work below.

**Case changes** (`hardware/case/case.py`, not started): add `board_main` and `board_face` to `PARTS` and a
`--pcb` option that drops the module holders, seats the main board on the ledge, moves the wall openings to
the board's switch, button and SD positions, and puts the lid openings over the face board's parts. Keep
`--check` passing; regenerate STLs, layout PNGs and renders together; the case-maker page gets the option
too (`tools/tests/case_geom.mjs` must still match).

## To confirm before drawing the schematic

1. **CC1101 module pin order.** The slot assumes the common 2 x 4 layout (GND, VCC, GDO0, CSN, SCK, MOSI,
   MISO, GDO2). Check the module that arrived.
2. **OLED header order.** Assumed GND, VCC, SCL, SDA. Some modules swap GND and VCC.
3. **Battery connector polarity** of the 503450 cells against J1.
4. **XIAO footprints.** Pad positions for the castellations and the bottom BAT pads, C5 and C3, from Seeed's
   drawings.
5. **MAX98357A SD_MODE.** The 1 M pull-up to VBAT copies the breakout; check the datasheet thresholds at
   3.0-4.2 V.
6. Everything from the hand-built units: C5 strapping levels, BE-180 baud, the IR resistor value, whether the
   SD card and CC1101 share the bus cleanly.

## Files and tooling (next)

- KiCad 8+ project in `hardware/pcb/carrier/` beside `carrier.py`. Draw the schematic from `nets.csv`, then
  compare KiCad's exported netlist with it.
- Use only libraries the project can redistribute; record sources in `docs/CREDITS.md`.
- CI: add a `kicad-cli` ERC + DRC job; attach Gerbers to `v*` releases.
- **License:** release the board files under CERN-OHL-S-2.0; firmware and tools stay GPL-3.0-or-later. Note it
  in `NOTICE` and the README when the KiCad files land.

## Bring-up checklist (revision A)

- **Power:** no short on VBAT or either 3V3; a reversed battery draws nothing; current with the switch off.
- **RF switch:** D8 HIGH gives about 0 V at the AD8318 with a full battery; D8 LOW gives 5.0 V down to a
  3.4 V battery; the AD8318 stays off through a reset.
- **Boot and flashing:** both XIAOs boot and flash over USB with everything fitted.
- **Functions:** SD mounts, GPS fixes, OLED and LEDs work, the speaker plays a clip, the mic hears an
  18-20 kHz tone, the ADC reads A0-A3 (A2 about 1.65 V, A3 about half the battery).
- **Radios against a hand-built unit:** Wi-Fi/BLE range, GPS time to fix and AD8318 readings match at the
  same spot.

## Before selling units

Even receive-only units need FCC Part 15 Subpart B (unintentional radiator) compliance before they're sold.
The radios are pre-certified modules, which keeps this simpler, but the finished device still has to comply.
Check the XIAO C5's and the CC1101 module's FCC IDs before relying on them.

## When to order

- three or more hand-built Sweeps work on hardware;
- the pin plan has gone through one round of fixes with no further changes (`test_carrier.py` then still
  passes, or the board has followed);
- the six items under "To confirm" are settled;
- a build of 25 or more units is actually planned.
