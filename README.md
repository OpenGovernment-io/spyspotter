# Spy Spotter

A pocket-sized, listen-only device that detects nearby surveillance technology and records where it was found.

![Spy Spotter prototype tiers](hardware/case/render/spy_spotter_tiers.png)

| Tier | Cost | What it adds |
|---|---|---|
| Dongle | ~$13 | The bare board on an Android phone's USB-C port: nothing to solder; the phone shows alerts and adds location |
| Mini (archived: not on the website, replaced by the Dongle) | ~$21 | One dual-band board, LED + buzzer, full signature database |
| Logger | ~$55 | GPS, screen, SD log |
| Pro | ~$74 + Rayhunter | Second board, spoken alerts, IR sensor, lens finder, encrypted upload, cell-site simulator warnings via [EFF Rayhunter](https://efforg.github.io/rayhunter/configuration.html) |
| Sweep | ~$121 + Rayhunter | 1 MHz-8 GHz RF sweep, sub-GHz, ultrasonic beacon mic |

Detects (all tiers, 2.4 and 5 GHz): Flock cameras, Raven sensors and batteries; other ALPR vendors; Axon and
other body cameras; police radios and gear; Fusus hubs; roadside sensors; camera vendors; smart glasses;
AirTag/SmartTag/Tile/Chipolo/Google trackers following you; drone Remote ID; card-skimmer modules.
300 signatures imported with provenance from SignalSweep, Eye Spy, FlipDeFlock and Flock-You.

Every tier logs the same open format, [SSDF](docs/DATA_FORMAT.md): one JSON object per line with clear keys
(`time`, `location`, `category`, `label`, `signal`, ...). `tools/spy.py` converts it for Google Earth (KML),
QGIS (GeoJSON), Excel (CSV), GPS apps (GPX), WiGLE, rfparty and DeFlock/OpenStreetMap, and forwards live alerts
to your phone (ntfy), Home Assistant (MQTT) or any webhook. Drop a log on https://opengovernment.io/surveillance/viewer/log.html to see
it on a map. See [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md).

**Setting one up:** open https://opengovernment.io/surveillance/setup/ in Chrome or Edge, plug the device in,
click Install, then fill in a short form. No code editing. Other ways: [docs/SETUP.md](docs/SETUP.md).
Building one: [docs/ASSEMBLY.md](docs/ASSEMBLY.md) (step by step for each tier).

Status: early prototype; firmware compiles, not yet hardware-tested. See [docs/PROTOTYPES.md](docs/PROTOTYPES.md),
[docs/LIMITATIONS.md](docs/LIMITATIONS.md), [docs/DATA_POLICY.md](docs/DATA_POLICY.md), [docs/CREDITS.md](docs/CREDITS.md).
License: GPL-3.0-or-later (see NOTICE).
