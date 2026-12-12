# Hardware upgrade plan

Parts that could be added to the four tiers, in the order worth doing them. Written 2026-11-14. Nothing here is
built or ordered unless it says so. Settle the first three before the carrier board
([CARRIER_BOARD.md](CARRIER_BOARD.md)) freezes the pin plan.

Prices are per device. The antenna prices are from the invoices in [`hardware/BOM.csv`](../hardware/BOM.csv);
every other price is an estimate from memory of typical hobby-breakout listings, not checked against a
current listing. The low end assumes generic multi-packs, the high end Adafruit or SparkFun boards.

## Where a new part can connect

The C5 scanner has 11 pins and Logger, Pro and Sweep use all of them, so new parts should be I2C.

| Board | I2C bus | Free pins |
|---|---|---|
| Mini (C5) | none wired yet | D5-D10 (D2/D3 are strapping pins: leave them) |
| Logger (C5) | D4/D5, shared with the OLED | none |
| Pro / Sweep scanner (C5) | D4/D5, shared with the OLED | none |
| Pro bridge (C3) | D4/D5, shared with the ADS1115 | D0, D8, D9 (D10 if no vibration motor); D8/D9 are strapping pins |
| Sweep bridge (C3) | D4/D5, shared with the ADS1115 | none |

The ADS1115 on the Pro and Sweep bridges has channel A3 free (A0 = IR, A1 = AD8318 on Sweep, A2 is reserved
for the carrier board's ID).

The carrier board ([CARRIER_BOARD.md](CARRIER_BOARD.md), "Room for upgrades and add-ons") has a place for most
of this page: the battery divider on A3 is fitted, there are footprints for the accelerometer, the clock, the
vibration motor driver and a GPIO expander for the Sweep bridge, and a Qwiic socket on each I2C bus.

## Done

| Feature | Cost | State |
|---|---|---|
| Zigbee / Thread (802.15.4) listening | $0: the C5's own radio | Firmware 0.8.0, baseline mode only. Compiles; not run on hardware. See [LIMITATIONS.md](LIMITATIONS.md). |

First hardware check for it: start baseline mode next to a Zigbee or Thread device and watch `ieee154.frames`
in `status`. If it stays 0, pausing the Wi-Fi sniffer is not enough for the radio to be handed over (the
untested part), and the coexistence settings need work.

## Do first

| # | Feature | Part | Cost | Tiers | Connects to |
|---|---|---|---|---|---|
| 1 | Dual-band antenna, external | Bingfu 2.4/5 GHz SMA + U.FL pigtail (ordered 2026-11-14) | $4.43 | any | U.FL on the C5, case built with `--sma` |
| 1 | Dual-band antenna, internal | dual-band U.FL FPC antenna (not ordered) | $2-4 | any | U.FL on the C5, inside the stock case |
| 2 | Battery gauge | MAX17048 breakout | $6-8 | Mini, Logger | I2C |
| 2 | Battery gauge | two resistors into ADS1115 A3 | under $0.10 | Pro, Sweep | bridge ADC |
| 3 | Accelerometer | LIS3DH breakout | $2-5 | all | I2C (polled: no interrupt pin needed) |

1. **Antenna.** The C5 ships with a 2.4 GHz-only antenna, so 5 GHz detection is weak until it is replaced.
   The external one needs no new work. An internal one needs a size check against the case and a holder in
   `case.py`. Measure both in the range test (CLAUDE.md, next step 7) before quoting any range.
2. **Battery gauge.** Gives the low-battery warning that firmware 0.6.0 left out for want of an ADC pin.
   Firmware: read it once a minute, add it to `status` and the self-test, warn below a threshold. The
   divider must keep 4.2 V under the ADS1115's supply (halving it is enough) and use high values
   (for example 2 x 100 kΩ) so it does not drain the cell.
3. **Accelerometer.** Three uses: sleep when the device has not moved for a while (battery life); tell the
   tracker follow gate "I was moving" indoors, where the 300 m rule has no GPS fix; flag the device itself
   being picked up. Firmware: a pure header for the motion logic with a host test, a settings field, and a
   `follow` key in SSDF (a minor version bump). The follow-gate change needs field testing before it is
   trusted.

## Worth doing later

| Feature | Part | Cost | Tiers | Connects to | Notes |
|---|---|---|---|---|---|
| Real-time clock | DS3231 module + CR2032 | $3-5 | all, most useful on the Mini | I2C | Timestamps without a GPS fix. Makes hash-chained logs more useful as a record. Firmware: `time` from the clock when GPS has none, clock set from GPS or the setup page. |
| Vibration motor holder | 10 mm coin motor + MOSFET | about $1 | Mini, Logger, Pro | buzzer pin; Pro bridge D10 | Firmware is done (0.6.0). Missing: the holder in `case.py`. Sweep has no free pin until the carrier board. |
| Pro locate button | 7 mm button (owned) | $0 | Pro | Pro bridge D0 | Firmware has locate mode; the Pro has no button for it. Send `LOCBTN` as the Sweep does. |
| Wipe / seal-now input | none: a very long press on the existing button | $0 | all | existing button | Partly covered by `seal_log`. Erasing is not reversible: decide what it erases and how it is confirmed before writing any code. |
| Thermal sensor | MLX90640 breakout | $40-75 | Sweep | I2C | Finds warm hidden cameras the lens finder misses. Expensive and 32 x 24 pixels: prototype on a bench before touching the case. |

## Not planned

| Feature | Why not |
|---|---|
| ADS-B or any SDR reception | Too much power, cost (about $30-40 plus a host computer) and size for a pocket device. |
| Secure element (ATECC608, about $5) | It signs with P-256, not Ed25519, so it would break the log-anchor signature format. |
| Anything that transmits | Hard rule 1: receive-only. |

## For every part that is added

- `hardware/BOM.csv` (tier, price, order status) and `docs/PROTOTYPES.md` (pin plan).
- `PARTS` and `TIERS` in `hardware/case/case.py` from measured sizes; `--check` passing; STLs, layout PNGs and
  renders regenerated together.
- `tier.h` feature flag, a self-test entry, and `has` in the `hello` reply so the pages can show it.
- The assembly guide for each tier it goes into (`docs/assembly/`), with its wiring figure.
- Logic in a pure header under `firmware/lib/common/` with a host test.
