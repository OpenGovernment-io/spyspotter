# Assembly guides

The Dongle is the one model that has been built and tested, and the only one the website displays:

| Guide | Boards | Adds | Case (outside, mm) |
|---|---|---|---|
| [Dongle](assembly/dongle.md) | 1 x XIAO ESP32-C5 | nothing: plugs into an Android phone, which shows alerts, makes the sound and adds location; screw-on antenna | 60 x 22.2 x 14.5 |

For a Dongle that is already put together and flashed, [assembly/dongle-quickstart.md](assembly/dongle-quickstart.md)
is the short version: five steps on the phone.

## In development

Each of these has its own complete guide (parts list, printed parts, wiring, bench test, build steps and how each
part is held in the case), but none has been built. Treat them as drafts:

| Guide | Boards | Adds | Case (outside, mm) |
|---|---|---|---|
| [Logger](assembly/logger.md) | 1 x FireBeetle 2 ESP32-C5-U (battery plugs in) | GPS, microSD log, screen, 3 LEDs | 85 x 58 x 29 |
| [Pro](assembly/pro.md) | FireBeetle C5 scanner + XIAO C3 bridge | full-time Wi-Fi and Bluetooth, 50 mm XLY speaker, IR sensor, lens finder, Rayhunter | 118 x 66 x 40 |
| [Sweep](assembly/sweep.md) | FireBeetle C5 scanner + XIAO C3 bridge | RF power sweep, sub-GHz, ultrasonic mic, 50 mm XLY speaker | 126 x 70 x 45 |

Printable PDFs of each guide, with all the drawings, are built into `docs/assembly/pdf/` by
`python docs/assembly/make_pdf.py` (needs `pip install markdown playwright` and
`python -m playwright install chromium`).

Start with the Dongle if you're new to the project: it exercises the signature database and both radios with
no wiring or soldering. It is one board on an Android phone's USB-C port, with a screw-on antenna (its small case
comes from `hardware/case/dongle.py`, not `case.py`; there is no PDF of its guide). Tier comparison and detection limits: [PROTOTYPES.md](PROTOTYPES.md). Setting a built
unit up: [SETUP.md](SETUP.md).

**Status (2026-12-11): only the Dongle has been built.** The Logger, Pro and Sweep guides come from the pin
plans, the case generator and part datasheets, and nobody has followed them yet. Correct them as you build.

## Archived

The Mini was archived on 2026-11-18: the Dongle replaced it as the one-board model. Its guide, case and firmware
target (`pio run -e mini`) stay in the repository and still build, but it is no longer offered.

| Guide | Boards | Adds | Case (outside, mm) |
|---|---|---|---|
| [Mini](assembly/mini.md) | 1 x XIAO ESP32-C5 | LED, buzzer, log in flash | 49 x 43 x 18 |

## For maintainers

The guides are self-contained on purpose, so shared steps (power wiring, GPS baud check, measuring
parts and `case.py --check`, mounting) are repeated in each. When you change one of those, change it in
every guide that has it. Sources of truth: pins in `firmware/src/scanner/pins.h` and the top of
`firmware/src/bridge/main.cpp`; part positions and holders in `hardware/case/case.py` (diagrams from
`hardware/case/layout.py`); parts in `hardware/BOM.csv`.

Figures in `docs/assembly/img/` are generated, never hand-edited: `python docs/assembly/figures.py`
(wiring and circuit diagrams; update its `PLANS` whenever a pin moves) and `python hardware/case/steps.py`
(labelled 3D views of each build stage; rerun after any change to `case.py`).
