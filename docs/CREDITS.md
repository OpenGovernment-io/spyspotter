# Credits and acknowledgements

Spy Spotter is mostly other people's work put together. Every detection method in it was published first by
someone else, and the firmware, the website and the tools all stand on free software. This page lists what the
project uses, who made it, and under what license.



If something is missing, credited to the wrong person or used in a way its license does not allow, please
say so and it will be fixed.

## What inspired the project

By late 2026 there was a good open-source detector for almost every kind of surveillance equipment a person
walks past: one for license-plate cameras, one for trackers, one for drones, one for cell-site simulators. Each
ran on its own device and most kept no record of where things were found. Spy Spotter began in November 2026 as
an attempt to carry them together in one pocket device that only listens, writes down where it heard each
thing, and can feed a careful public map. These are the projects that showed it could be done:

| Project | Made by | What Spy Spotter owes it |
|---|---|---|
| [Rayhunter](https://github.com/EFForg/rayhunter) | Electronic Frontier Foundation | Cell-site simulator detection on a cheap hotspot. Spy Spotter does not copy it: a Pro or Sweep reads warnings from a separate Rayhunter over its local API. Without one, no model detects cell-site simulators. |
| [Flock-You](https://github.com/colonelpanichacks/flock-you) | Colonel Panic | Showed that Flock cameras can be recognised on an ESP32 by their Wi-Fi and Bluetooth signatures. The first signature lists came from here. |
| [DeFlock](https://deflock.me) | DeFlock community | The crowd-sourced map of license-plate readers, and the research behind the Flock signatures. It is where reviewed camera finds are meant to go, through OpenStreetMap. |
| [SignalSweep](https://github.com/B0z0dcl0wn/SignalSweep) | B0z0dcl0wn | The closest all-in-one scanner (trackers, Flock devices, drones, deauth bursts on an ESP32-C5), and the largest source of signatures. |
| [Eye Spy](https://github.com/simeononsecurity/eye-spy) | SimeonOnSecurity | Graded Flock address lists, factory-default addresses, camera vendors, skimmers, and the rule that a tracker must follow you before it alerts. |
| [FlipDeFlock](https://github.com/ReconGrunt/FlipDeFlock) | ReconGrunt | The model for a listen-only detector that logs each find with a GPS position and a confidence score; also vendor tables. |
| [AirGuard](https://github.com/seemoo-lab/AirGuard) | Secure Mobile Networking Lab (SEEMOO), TU Darmstadt | The published method for telling a tracker that follows you from one you merely pass. The approach is used; no code or data was copied. |
| [Mesh-Mapper](https://www.jaredwatkins.com/research/drone-detection/open-source/mesh-mapper/) | Colonel Panic, building on Cemaxecuter's decoding work | Drone Remote ID detection on a XIAO ESP32 board. |
| [Flock-You fork with Raven detection](https://github.com/VirtuallyScott/flock-you) | VirtuallyScott, with data from GainSec | Showed that Raven acoustic sensors can be recognised by their Bluetooth services. It has no license, so nothing was taken from it; the Raven signatures used here come from Eye Spy. |

## Special thanks

- **The Electronic Frontier Foundation**, for Rayhunter and for publishing it so that others can build on it.
- **The DeFlock community and DeFlockJoplin**, for mapping license-plate readers by hand and in public.
- **Colonel Panic**, **B0z0dcl0wn**, **SimeonOnSecurity** and **ReconGrunt**, who published their detectors under
  licenses that let this project reuse their signature data.
- **The researchers those projects credit**: @NitekryDPaul / OrdoOuroborous (the Flock address field dataset),
  GainSec (Raven Bluetooth services), dougborg (Flock-You pull request 39), wgreenberg and Cemaxecuter.
- **SEEMOO at TU Darmstadt**, for publishing how AirGuard decides that a tracker is following someone.
- **OpenStreetMap contributors**, whose map is both the background of the log viewer and the home of the
  camera locations.
- **Kenney**, for giving away interface sounds with no conditions, and **hexgrad**, for the Kokoro voice model.
- **Everyone who maintains the libraries below.** None of this would run without them.
- **Contributors** who send in camera finds: the [leaderboard](https://opengovernment.io/surveillance/leaderboard/) is their credit.

## Detection signatures

All 299 signatures are imported by `tools/import_signatures.py` from these four projects at a fixed commit.
Each entry in `firmware/signatures/signatures.json` records the project, file, line, commit and license it
came from; 76 are confirmed by more than one project.

| Source | Commit | License | What it contributed |
|---|---|---|---|
| [SignalSweep](https://github.com/B0z0dcl0wn/SignalSweep) | 3af18d99c4f2 | GPL-3.0-or-later | 187 rules: license-plate reader vendors, body cameras, police radios and gear, Fusus, roadside sensors, smart glasses, trackers, drone makers |
| [Eye Spy](https://github.com/simeononsecurity/eye-spy) | 5dba436175fd | Apache-2.0, with NOTICE | Flock address tiers, factory-default addresses, camera vendors, network-name keywords, Raven, skimmers, tracker follow gate |
| [FlipDeFlock](https://github.com/ReconGrunt/FlipDeFlock) | 343f87e5dc38 | GPL-3.0-or-later (name and logo not licensed) | Vendor tables: Axon, Ubicquia, Motorola Solutions, Verkada, Genetec, Avigilon, Utility, Digital Ally, drones |
| [Flock-You](https://github.com/colonelpanichacks/flock-you) | 1e814bc07ec9 | MIT | The original Flock address and network-name lists |

Because two of these are GPL-3.0, Spy Spotter as a whole is GPL-3.0-or-later. The license notices are in
`NOTICE` and `docs/licenses/`.

## Firmware

| Software | Made by | License | Used for |
|---|---|---|---|
| [Arduino-ESP32](https://github.com/espressif/arduino-esp32) and [ESP-IDF](https://github.com/espressif/esp-idf) | Espressif Systems | LGPL-2.1 and Apache-2.0 | The core every board runs: Wi-Fi, Bluetooth and 802.15.4 receive, storage |
| [pioarduino platform](https://github.com/pioarduino/platform-espressif32) | pioarduino contributors | Apache-2.0 | Builds for the XIAO ESP32-C5 |
| [PlatformIO](https://platformio.org) | PlatformIO Labs | Apache-2.0 | Build system |
| [NimBLE-Arduino](https://github.com/h2zero/NimBLE-Arduino) | h2zero, on Apache NimBLE | Apache-2.0 | Bluetooth scanning (passive only) |
| [ArduinoJson](https://arduinojson.org) | Benoît Blanchon | MIT | Settings and log records |
| [libsodium](https://libsodium.org) | Frank Denis and contributors | ISC | Signed and sealed logs, signed signature updates |
| [LittleFS](https://github.com/littlefs-project/littlefs) | littlefs contributors | BSD-3-Clause | The Dongle's log and the bridge's sound clips |
| [TinyGPSPlus](https://github.com/mikalhart/TinyGPSPlus) | Mikal Hart | LGPL-2.1-or-later | Reading the GPS |
| [Adafruit SSD1306](https://github.com/adafruit/Adafruit_SSD1306), [GFX](https://github.com/adafruit/Adafruit-GFX-Library), [ADS1X15](https://github.com/adafruit/Adafruit_ADS1X15) | Adafruit Industries | BSD | Screen; the Pro and Sweep analog inputs |
| [Adafruit BusIO](https://github.com/adafruit/Adafruit_BusIO) | Adafruit Industries | MIT | I2C and SPI helpers |
| [Adafruit NeoPixel](https://github.com/adafruit/Adafruit_NeoPixel) | Adafruit Industries | LGPL-3.0 | Alert lights |
| [SmartRC-CC1101-Driver-Lib](https://github.com/LSatan/SmartRC-CC1101-Driver-Lib) | LSatan, from the ELECHOUSE CC1101 library by Michael and Wilson Shen | Its own terms: free to use, edit and distribute with reference to the source | Sub-GHz listening on the Sweep. Only its receive functions are called. |

## Tools, case design and guides

| Software | License | Used for |
|---|---|---|
| [PyNaCl](https://github.com/pyca/pynacl) | Apache-2.0 | Keys, sealed logs, contributor uploads |
| [jsonschema](https://github.com/python-jsonschema/jsonschema) | MIT | Checking records against the data format |
| [Requests](https://requests.readthedocs.io) | Apache-2.0 | Downloads, uploads, phone alerts |
| [pySerial](https://github.com/pyserial/pyserial) | BSD-3-Clause | Talking to a device over USB |
| [Eclipse Paho MQTT](https://github.com/eclipse-paho/paho.mqtt.python) | EPL-2.0 / EDL-1.0 | Home Assistant and MQTT alerts |
| [CadQuery](https://github.com/CadQuery/cadquery) | Apache-2.0 | The printed case design |
| [NumPy](https://numpy.org), [SciPy](https://scipy.org), [Matplotlib](https://matplotlib.org), [Pillow](https://python-pillow.org) | BSD-style and MIT-style | Case renders, layout drawings, sound processing |
| [Python-Markdown](https://python-markdown.github.io) | BSD-3-Clause | Turns the guides (and this page) into web pages |
| [Playwright](https://playwright.dev) | Apache-2.0 | Printable PDF guides, page checks |

## Alert sounds

| Sound | Made by | License |
|---|---|---|
| Tones before each alert: [Interface Sounds](https://kenney.nl/assets/interface-sounds) | Kenney | CC0 1.0 |
| Spoken names: generated with [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) | hexgrad | Apache-2.0 (model) |
| Geese (Animals theme): "Geese Honking (loud)" | U.S. Fish and Wildlife Service, via Wikimedia Commons | Public domain |
| Pig (Animals theme): "Mudchute pig 1" | Secretlondon, via Wikimedia Commons | CC BY-SA 3.0; the pig clips carry the same license |
| Optional pig: "Pig grunt" | erdie, freesound.org | CC BY 3.0 |
| Optional pig: "piglet-squeal-01" | Foleyhaven, freesound.org | CC0 |

`tools/make_sounds.py` writes the credits a set needs to `SOURCES.txt`, which travels with the clips.

## Data and services

| Source | Made by | Terms | Used for |
|---|---|---|---|
| [OpenStreetMap](https://www.openstreetmap.org/copyright) via the [Overpass API](https://overpass-api.de) | OpenStreetMap contributors; Overpass by Roland Olbricht and contributors | ODbL 1.0 | Already-mapped cameras, fetched by the user with `spy osm-fetch` (kept on their own computer) |
| [IEEE Registration Authority](https://standards-oui.ieee.org) | IEEE | Public listing | Device maker names (`spy oui`, and the viewer's device details). The site build downloads the four listings and serves them as one file, `/viewer/oui.tsv`, whose header keeps their source URLs, download date and checksums. |

The tools also write files for, or send alerts to, other people's projects: [WiGLE](https://wigle.net),
[rfparty](https://rfparty.xyz), [JOSM](https://josm.openstreetmap.de), [ntfy](https://ntfy.sh),
[Home Assistant](https://www.home-assistant.io), Google Earth (KML) and QGIS (GeoJSON). Spy Spotter is not
affiliated with any of them.

## Hardware and reading

- **Seeed Studio**, for the XIAO ESP32-C5 and ESP32-C3 boards every model is built on, and their wiki.
- **CNX Software**, whose review noted that the XIAO ESP32-C5 ships with a 2.4 GHz antenna, not a dual-band one.
- **Hackaday** ("Detecting Surveillance Cameras With The ESP32", 26 September 2025) and **CircuitDigest**
  (on SignalSweep, 13 October 2026), where Flock-You, DeFlock and SignalSweep were found.

## How it was written

Much of the code, tests and documentation was written with Claude, Anthropic's AI model, working under the
maintainer's direction. The mistakes are the project's own, not those of anyone credited above.

## Names and trademarks

Flock, Raven, Axon, AirTag, SmartTag, Tile and the other product names belong to their owners. They are used
only to say what the device recognises. Spy Spotter is not affiliated with or endorsed by any company or
project named on this page.
