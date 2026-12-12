# Wiring

Step-by-step builds per tier: [ASSEMBLY.md](ASSEMBLY.md).

Pin plans for every tier are in [PROTOTYPES.md](PROTOTYPES.md#pin-plans) and in code at `firmware/src/scanner/pins.h` and the top of `firmware/src/bridge/main.cpp`. Strapping pins differ per board: see the pin plans.

## Power
Logger, Pro, Sweep: battery (JST-PH 2.0 plug, polarity checked) -> JST-PH switch cable -> the FireBeetle's battery
socket. Nothing is soldered to a battery. The FireBeetle's always-on 3V3 (right-hand header, next to RST) powers every
module, the LEDs, the amp, the lens finder and, on Pro/Sweep, the C3 bridge through its 3V3 pin (on a jumper plug:
pull it off before plugging USB into the bridge). Common ground everywhere. Charge only through the scanner's USB-C.

Mini (archived): battery -> SS12D00 switch -> BAT pads on the XIAO, LED VCC.

## Sweep extras
- AD8318 + MT3608 boost (3.3 -> 5 V, from the scanner's 3V3) behind a P-MOSFET load switch (AO3407; the AO3401 also works now the source is at 3.3 V); gate on bridge D8 (HIGH = off).
- AD8318 VOUT -> resistor divider (e.g. 10k/10k) -> ADS1115 A1. IR photodiode circuit -> ADS1115 A0.
- CC1101 on the scanner SPI bus (shared with the SD card), CS on the FireBeetle's D2. Receive-only.
- INMP441: BCLK/WS shared with the amp (bridge D1/D2), SD -> bridge D10, L/R -> GND.
