# Detection signatures

`signatures.json` is the single source of truth: 299 signatures in 15 categories, each recording which
upstream project(s), file, line and pinned commit it came from, and that project's license.
76 entries are confirmed by more than one project.

| Source | License | What it contributed |
|---|---|---|
| [SignalSweep](https://github.com/B0z0dcl0wn/SignalSweep) @ 3af18d99c4f2 | GPL-3.0-or-later | 187 rules: ALPR vendors, body cams, police radios/radar/lightbars, Fusus, roadside sensors, smart glasses, trackers, drone makers, attack gear |
| [eye-spy](https://github.com/simeononsecurity/eye-spy) @ 5dba436175fd | Apache-2.0 + NOTICE | Flock OUI tiers, factory-default MACs, camera vendor OUIs, SSID keywords, Raven range, Penguin services, skimmers, tracker follow gate |
| [FlipDeFlock](https://github.com/ReconGrunt/FlipDeFlock) @ 343f87e5dc38 | GPL-3.0-or-later | Vendor tables: Axon, Ubicquia, Motorola Solutions, Verkada, Genetec, Avigilon, Utility, Digital Ally, drones |
| [Flock-You](https://github.com/colonelpanichacks/flock-you) @ 1e814bc07ec9 | MIT | Original Flock OUI and SSID lists |

Not imported: VirtuallyScott/flock-you (no license). AirGuard is credited for the tracker-following approach;
no code or data copied.

## Our corrections (table version 2, 2026-11-20)

After false Flock reports, every Flock MAC prefix was checked against the IEEE registry: only `b4:1e:52`
is assigned to Flock Safety. `adjust()` in `tools/import_signatures.py` changes three things on import,
and writes a `note` on each entry it touches:

- **Consumer-product prefixes are weak** (70 -> 30): Espressif `3c:61:05`, `3c:71:bf`, `a4:cf:12`, Samsung
  `48:27:ea`, Huawei `d4:bb:e6`. Alone they matched smart plugs, phones and TVs; with a Flock SSID keyword
  they still add up to an alert.
- **Made-up address ranges are dropped**: `82:6b:f2` has the locally administered bit set (the range phones
  use for private Wi-Fi addresses), so it is no vendor's block. Any such prefix is dropped.
- **Word-like SSID keywords match whole words only** (`ssid_word`): `raven`, `penguin`, `fs ext`,
  `fs ext battery`, `flck`. "Raven-0042" matches; "RavensFan", "Craven Home", "PenguinHouse" don't.

The module makers' prefixes (Liteon, Silicon Labs, USI) keep upstream's weight: Flock's hardware is built
on their modules. The viewer asks the owner to look again at a find that rests on one of those alone
before it is shared.

## Pipeline
```
python tools/import_signatures.py --upstream <dir with clones>   # -> signatures.json (re-run to update)
python tools/gen_signatures.py                                   # -> firmware/lib/signatures/signatures_gen.h
g++ -std=c++17 -DSIG_WITH_LABELS -I firmware/lib/signatures tools/test_signatures.cpp -o /tmp/t && /tmp/t
```
Updating upstream: bump the commit in `SOURCES`, re-run, and review the JSON diff before committing.
Then raise the number in `VERSION` (the table version) and re-run `gen_signatures.py`.

## Updates without reflashing (firmware 0.9.0+)

`signatures.bin` is the same tables as a signed file (format SSG1: `tools/sigbundle.py`, loader
`firmware/lib/signatures/sigbundle.h`). A device uses it only if all three hold, otherwise it keeps its
built-in tables and says why:

1. it is signed by the project's key, whose public half is compiled in (`firmware/lib/signatures/sigkey.h`);
2. it was made for the same category list as the firmware;
3. its table version is higher than the firmware's own.

Getting it onto a device: copy it to the SD card as `signatures.bin` (Logger, Pro, Sweep), or send it over
USB with `spy sigs --port COM5 --send signatures.bin` or the settings page (any tier; the Mini keeps it in
flash). Pro and Sweep pass it on to the bridge board, which checks the signature again.

Maintainer steps, once: `spy sigkey --new` (makes `~/.spyspotter/sigsign.key`: back it up offline, it
decides what every device detects), `spy sigkey --pin` (writes `sigkey.h`), commit, release firmware.
For each update: bump `VERSION`, `gen_signatures.py`, `spy sigs --build signatures.bin`.
**Until a key is pinned, `sigkey.h` is all zero and every device refuses every bundle.**
The bundle carries signatures only. Rules (follow gate, minimum signal, standard services) and new
categories still need new firmware.

## Rules of the road
- Don't hand-add signatures without a source. Generic chip-vendor OUIs (Espressif, Liteon, Qualcomm Atheros)
  are only weak evidence; upstream projects already learned this the hard way.
- Tiers: `alert` (weight >= 70) may alert alone; `listed` (60) is reported but never alerts alone;
  `weak` only supports other evidence.
- Trackers alert only through the follow gate (3+ sightings over 30 min, no gap > 5 min).
- `HACKING_GEAR` and `FLEET` are off by default. `TRACKER`, `GLASSES`, `HACKING_GEAR`, `SKIMMER` and `OTHER`
  are never published.
