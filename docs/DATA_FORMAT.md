# Spy Spotter Detection Format (SSDF) 1.6

Every Spy Spotter writes the same thing, on every tier: **one JSON object per line** (JSON Lines, UTF-8).
The file is `log.jsonl` on the SD card (Logger, Pro, Sweep), the flash log on the Mini and Dongle (`spy dump`), and the
USB serial output on any tier (`spy live`). Lines that start with `#` are console messages, not records.

- Machine-readable schema: [`schema/ssdf-1.6.schema.json`](schema/ssdf-1.6.schema.json) (JSON Schema 2020-12)
- Firmware 0.13.0 and later writes `"ssdf":"1.6"` (`sample`: position samples of fixed cameras, see
  [Position samples](#position-samples-16)); 0.11.0-0.12.0 wrote `"1.5"` (category `DEVICE`, confidence tier `seen`);
  0.10.0 wrote `"1.4"` (adds the `dongle` tier and `location.source`);
  0.8.0 and 0.9.0 wrote `"1.3"` (the `ieee802154` sensor and its `target` keys);
  0.7.0 wrote `"1.2"` (`chain`, `follow.moved_m` and three categories);
  0.5.1 to 0.6.0 wrote `"1.1"` (`target.addr_type`), older firmware `"1.0"`. Each version only adds keys, so
  every older record is a valid 1.6 record.
- Check that a log was not changed after the device wrote it: `python tools/spy.py verify log.jsonl`
  (see "Tamper evidence" below). A sealed log is opened first with `spy open`.
- Example: [`examples/sample.jsonl`](examples/sample.jsonl) (synthetic data)
- Check a file: `python tools/spy.py validate log.jsonl`

## Example

```json
{"ssdf":"1.1",
 "device":{"id":"det-01","tier":"pro","firmware":"0.5.1"},
 "seq":1042, "time":"2026-10-01T13:10:05Z", "uptime_s":4211,
 "location":{"lat":41.3072,"lon":-72.920133,"sats":9,"hdop":1.1,"accuracy_m":3},
 "sensor":"wifi", "category":"FLOCK", "label":"Flock camera (Wi-Fi OUI)",
 "confidence":{"weight":90,"total":160,"tier":"alert"},
 "signal":{"rssi_dbm":-66,"channel":6,"band_ghz":2.4},
 "target":{"mac":"b4:1e:52:aa:bb:cc","ssid":"Flock-A1B2C3"},
 "signature":{"id":"sig0012","count":2}}
```

(The device writes each record on a single line; it is wrapped here for reading.)

## Fields

| Key | Type | Always? | Meaning |
|---|---|---|---|
| `ssdf` | string | yes | Format version: `"1.5"` (firmware 0.11.0+), `"1.4"` (firmware 0.10.0), `"1.3"` (firmware 0.8.0-0.9.0), `"1.2"` (firmware 0.7.0), `"1.1"` (firmware 0.5.1-0.6.0, or a tool that added a 1.1 key to an older record), `"1.0"` from older firmware. Readers should accept any `1.x`. |
| `device.id` | string | yes | Unit name you set (`DEV_ID` in firmware). Never a hardware serial. |
| `device.tier` | string | yes | `mini`, `dongle` (1.4), `logger`, `pro` or `sweep`. |
| `device.firmware` | string | yes | Firmware version, e.g. `0.3.0`. |
| `seq` | integer | yes | Record number, per device, survives reboots. **(`device.id`, `seq`) is the unique key.** |
| `time` | string or null | yes | UTC, ISO 8601 with `Z`. From GPS; on the Mini and Dongle (firmware 0.10.0+), from the clock of the phone or computer on the USB cable, once it has sent it. `null` before the first fix, and on a Mini or Dongle that no host has given the time since it was switched on. |
| `uptime_s` | integer | yes | Seconds since boot, so records without a clock still sort. |
| `location` | object or null | yes | `lat`, `lon` (WGS84 decimal degrees, 6 dp), and when known `sats`, `hdop`, `accuracy_m` (rough: HDOP × 2.5 m). It is **where the detector was**, not where the detected device is. `null` without a fix. |
| `location.source` | string | 1.4, host positions | `host`: the position came from the phone or computer on the USB cable (Mini, Dongle), and `accuracy_m` is what that host reported. Absent: the device's own GPS. |
| `sensor` | string | yes | What heard it: `wifi`, `ble`, `ieee802154` (1.3: Zigbee / Thread, baseline mode only), `rayhunter`, `ir`, `rf`, `subghz`, `ultrasonic`, `system`. |
| `category` | string | yes | What it is (table below). |
| `label` | string | usually | Plain-language name, from the signature database or the sensor. |
| `confidence.weight` | integer 0-100 | signatures | Weight of the strongest matching signature. |
| `confidence.total` | integer | signatures | Sum of all matching signature weights. |
| `confidence.tier` | string | usually | `alert` (≥70 on its own), `listed` (60), `weak` (supporting only), `follow` (tracker passed the follow gate), `sensor` (non-signature sensor), `seen` (1.5: a `DEVICE` record). |
| `confidence.severity` | string | Rayhunter | `low`, `medium` or `high`, as Rayhunter reported it. |
| `signal.rssi_dbm` | integer | radio | Received signal strength. Stronger (closer to 0) means nearer. |
| `signal.channel`, `signal.band_ghz` | int, 2.4 or 5 | Wi-Fi, 802.15.4 | Channel the frame was heard on. For `ieee802154` it is the 802.15.4 channel, 11-26 (all 2.4 GHz). |
| `signal.freq_mhz` | number | sub-GHz, ultrasonic | Frequency (ultrasonic is given in MHz too: 0.019 = 19 kHz). |
| `signal.level` | number | IR, RF, ultrasonic | Raw sensor level: RF dBm, ultrasonic SNR dB. |
| `target.mac` | string | radio | Broadcast MAC, lowercase `aa:bb:cc:dd:ee:ff`. **Private.** |
| `target.ssid`, `target.name` | string | when broadcast | Wi-Fi network name / BLE advertised name. **Private.** |
| `target.mfr_id` | integer | BLE | Bluetooth SIG company ID (76 = Apple). |
| `target.services` | array of strings | BLE | Advertised service UUIDs (`fd44`, or full 128-bit). |
| `target.addr_type` | string | BLE, 1.1 | `public` (the advertiser's IEEE-assigned address) or `random` (static or private, made up by the device). Firmware 0.5.1+. |
| `target.pan_id`, `target.short_addr` | strings | 802.15.4, 1.3 | The network's 16-bit PAN ID and the device's 16-bit address in it, 4 hex digits each. The network hands out the short address; it can change when a device rejoins. **Private.** |
| `target.eui64` | string | 802.15.4, 1.3, when heard | The device's 64-bit address, `aa:bb:cc:dd:ee:ff:00:11`. Only some frames carry it. Zigbee devices use an IEEE-assigned one; Thread devices make theirs up. **Private.** |
| `target.proto` | string | 802.15.4, 1.3, when known | `zigbee` or `thread`: a guess from the frame layout. |
| `target.vendor` | object | 1.1, tools only | Who the IEEE assigned the MAC's block to: `name`, `registry` (`MA-L`/`MA-M`/`MA-S`/`IAB`), `prefix` (hex), `db` (date of the IEEE download). Added by `spy vendors` or `convert --vendors`, never by firmware. See [Vendor names](#vendor-names-from-mac-addresses). **Private**, like the MAC. |
| `signature.id` | string | signatures | `sig0012`: the entry in `firmware/signatures/signatures.json`, with its upstream source. |
| `signature.count` | integer | signatures | How many signatures matched. |
| `follow.sightings`, `follow.minutes` | integers | trackers | Why a tracker alerted: seen N times over M minutes. |
| `follow.moved_m` | integer | trackers, 1.2, with GPS | Farthest the tracker was seen from where this run of sightings began, in meters. |
| `chain.prev` | string | 1.2 | Base64 SHA-256 of the previous record's line, exactly as written. `""` on the first record a device chained. |
| `chain.key`, `chain.sig` | strings | 1.2, anchors | On `STATUS` records labelled `Log anchor`: the device's Ed25519 public key and its signature. |
| `detail` | string | sometimes | Free text: Rayhunter's message, sensor reading, boot notice. |
| `sample` | `true` | 1.6, fixed cameras | A position sample between alerts, for `spy pinpoint`: see [Position samples](#position-samples-16). Absent on every other record. **Private** (it traces your route). |

Unknown keys are allowed; readers must ignore what they do not understand.

## Vendor names from MAC addresses

`tools/oui.py` looks up the first 24, 28 or 36 bits of a MAC in the IEEE Registration Authority's public
listings (MA-L, MA-M, MA-S and the older IAB), offline:

```bash
python tools/spy.py oui --update                 # download the IEEE CSVs once (or --from DIR)
python tools/spy.py vendors log.jsonl            # count records per vendor
python tools/spy.py vendors log.jsonl -o tagged.jsonl
python tools/spy.py convert log.jsonl --to csv --vendors
python tools/spy.py oui b4:1e:52:aa:bb:cc        # one address
```

The database lives in `~/.spyspotter/oui.tsv` (not in git). Its header records each source URL, the
download date and each file's SHA-256, and each tag carries that date in `vendor.db`.

What a vendor name means, and doesn't:

- It names whoever **registered the address block**. That is usually the maker of the radio chip or module,
  not the brand on the product, and never who installed or operates the device. Many products show their
  module maker's name, and some vendors register their own block (Flock Safety holds `b4:1e:52`).
  Categories still come from the signatures; the vendor helps a person review a hit.
- `Private` means the registrant paid the IEEE to hide its name.
- **Randomized addresses are never tagged.** If the second hex digit is `2`, `6`, `a` or `e`, the address
  is locally administered: the device made it up (phone Wi-Fi randomization, many BLE devices).
- **BLE records are tagged only with `"addr_type":"public"`.** A BLE random static address can look exactly
  like an IEEE-assigned one (its local bit is not a reliable sign), so random addresses and logs from firmware
  before 0.5.1 (no `addr_type`) are never tagged. Most phones and trackers advertise random addresses; for
  those, `target.mfr_id` (the Bluetooth SIG company ID in the advertisement) names the maker instead.
- No public database maps a MAC to an owner or operator.

## Categories

Signature categories: `FLOCK`, `ALPR`, `ACOUSTIC`, `BODYCAM`, `POLICE_GEAR`, `RADIO`, `CAMERA`, `CRIME_CENTER`,
`ROADSIDE`, `FLEET`, `GLASSES`, `TRACKER`, `DRONE`, `SKIMMER`, `HACKING_GEAR`, `OTHER`.
`HACKING_GEAR` and `FLEET` are off by default in firmware.

Sensor categories:

| Category | Sensor | Tier |
|---|---|---|
| `DEAUTH` | wifi: 20+ deauth/disassociation frames in 2 s | all |
| `CELL_SITE_SIMULATOR` | rayhunter: a warning from EFF Rayhunter. **Only with a Rayhunter hotspot** (Pro, Sweep). | Pro, Sweep |
| `IR_ILLUMINATOR` | ir: infrared flood light (ALPR/CCTV at night) | Pro, Sweep |
| `RF_STRONG` | rf: strong broadband emitter during an RF sweep | Sweep |
| `SUBGHZ_TX` | subghz: transmitter on 315/433/868/915 MHz during a sweep | Sweep |
| `ULTRASONIC_BEACON` | ultrasonic: 18-20 kHz audio beacon | Sweep |
| `ROGUE_AP` | wifi (1.2): one network name announced both open and secured within a minute (possible evil twin), or 30+ new made-up access points in 2 s (beacon flood) | all |
| `BLE_FLOOD` | ble (1.2): 25+ pairing pop-up advertisements from new random addresses in 5 s | all |
| `NEW_DEVICE` | wifi/ble (1.2), ieee802154 (1.3): in baseline mode, a transmitter that was not there when the baseline was learned | all (802.15.4: not the S3 Pro scanner) |
| `STATUS` | system: boot and other device notices, not a detection | all |
| `DEVICE` | wifi/ble (1.5): any other device the radios heard: no signature match, or one that did not reach an alert (weak evidence, a tracker not seen following you, a category you don't log). At most one record per device per 10 minutes; `detail` names a weak match. Never alerts by default; phones' random Wi-Fi probe addresses are left out. On Pro/Sweep the BLE ones come from the bridge. | all |

Only `FLOCK`, `ALPR`, `ACOUSTIC`, `CRIME_CENTER` and `ROADSIDE` (fixed infrastructure) can ever be exported
publicly. See [DATA_POLICY.md](DATA_POLICY.md).

## Reading SSDF in your own code

```python
import json
for line in open("log.jsonl"):
    if line.startswith("{"):
        r = json.loads(line)
        if r["category"] == "FLOCK" and r["location"]:
            print(r["time"], r["location"]["lat"], r["location"]["lon"], r["signal"]["rssi_dbm"])
```

```bash
jq -c 'select(.confidence.tier=="alert") | {time, category, label, rssi: .signal.rssi_dbm}' log.jsonl
```

Or use `tools/ssdf.py` (`ssdf.load()`, `ssdf.validate()`), which also upgrades old logs.

## Contributor upload batches

Contributors' uploads ([CONTRIBUTE.md](CONTRIBUTE.md)) carry unchanged SSDF 1.x records in a container
(made by `tools/contrib.py`):

```
sealed_box(project_pk,  "SSU1" | account_pk (32 B, Ed25519) | sig (64 B) | payload)
sig     = Ed25519 signature of "SSU1" | payload
payload = UTF-8 JSON {"v": 1, "name": str|null, "listed": bool, "client": str, "records": [SSDF 1.x, ...]}
```

The account id is lowercase base32 of the first 10 bytes of SHA-256(account_pk). Files are named
`<32 random hex>.bin`. A batch holds at most 2000 records, and only `PUBLIC_ALLOWED` categories with a position.

## Tamper evidence (1.2)

Every record links to the one before it: `chain.prev` is the base64 SHA-256 of the previous record's line,
byte for byte, without the newline. At power-on and every hour the device writes an anchor, a `STATUS`
record labelled `Log anchor`, whose `chain` also has `key` (the device's Ed25519 public key) and `sig`, the
signature of the text `SSDF-ANCHOR1|<device.id>|<seq>|<chain.prev>`. Because `prev` depends on everything
before it, one valid anchor vouches for every earlier record in an unbroken run.

`spy verify log.jsonl` checks the links and signatures and says how far the log is signed. The device's
key is shown by `spy setup --status` and on the settings page, so you can tell a log signed by your device
from one re-signed by someone else.

What it shows: records were not edited, inserted or removed after the anchor was written, by anyone without
the device's key. What it does not show: that a detection was right; that nothing was cut off the end after
the last anchor, or off the start; or that the key never left the device (its flash is not encrypted, so
someone with the device and tools can copy it). Verification needs the lines as the device wrote them: a
tool that rewrites records (`convert --to jsonl`, `vendors -o`) changes the bytes and breaks the links.

## Position samples (1.6)

A fixed camera alerts once per 60 s cooldown, so one drive-by logs 1-3 records of it: too few for
`spy pinpoint` to place it. Firmware 0.13.0+ also logs a **sample** of a fixed camera (`FLOCK`, `ALPR`,
`ACOUSTIC`, `CRIME_CENTER`, `ROADSIDE`) heard inside its cooldown, when all of these hold
(`firmware/lib/common/sample.h`):

- the device has a position (GPS, or the phone's with `location.source` `host`);
- at least 2 s since that camera's last record or sample, and at least 15 m moved since then;
- fewer than 64 samples in this pass (a pass ends after 5 minutes without hearing it).

Parked next to a camera gives none. A sample has the same `category` and `sensor` as the camera's alerts,
`"sample": true`, `signal` (`rssi_dbm`, `channel`, `band_ghz`), `target.mac` (and `addr_type` on BLE),
`signature.id`, and the usual envelope (`time`, `location`, `seq`, `chain`); no `label` or `confidence`. It never
alerts and respects the log mask. Setting `samples` (default on; off on the Dongle and Mini, whose flash log
holds only ~400 records) turns it off. On Pro/Sweep, BLE detections come from the bridge, which has its own
cooldown: only the scanner's Wi-Fi hits are sampled there.

A sample is a measurement, not another sighting: `spy pinpoint` fits it with the camera's alerts (same
category + MAC), while `ssdf.is_detection()` is false for it, so `report`, `request`, `sites`, `clusters()`,
`export-public`, `export-osm`, `convert` (except to `jsonl`, `gpx` and `rfparty`, which keep everything),
`live` forwarding and contributor uploads leave it out.

```json
{"ssdf":"1.6","device":{"id":"det-01","tier":"pro","firmware":"0.13.0"},"seq":58,"time":"2026-10-01T13:10:07Z","uptime_s":4307,"location":{"lat":41.30736,"lon":-72.91983,"sats":9,"hdop":1.1,"accuracy_m":3},"sensor":"wifi","category":"FLOCK","sample":true,"signal":{"rssi_dbm":-72,"channel":6,"band_ghz":2.4},"target":{"mac":"b4:1e:52:aa:bb:cc"},"signature":{"id":"sig0012"},"chain":{"prev":"..."}}
```

## Sealed logs

With the `seal_log` setting on, the log file holds no readable records. At each power-on the device makes
a new X25519 key pair, writes `#SEAL1 <base64 ephemeral public key>`, and then writes each record as
`#E <n> <base64 ciphertext>`: libsodium `crypto_box` of the record line to your public key
(`recipient_pk`), with nonce `n` as 8 little-endian bytes followed by 16 zero bytes. The device does not
keep the ephemeral secret, so it cannot read its own log back, and neither can someone who takes the card.
`spy open log.jsonl -o plain.jsonl` decrypts it with `~/.spyspotter/private.key`; the result is ordinary
SSDF, hash chain included. Lines starting with `#` are skipped by every reader, so a sealed file looks empty
to older tools. USB serial output is not sealed. Formats in code: `tools/seclog.py`,
`firmware/lib/common/seclog.h`.

## Versioning and older logs

- Additive changes (new optional keys, new categories) bump the minor version. Readers keep working.
  1.1 (2026-11): `target.addr_type` (firmware 0.5.1+, BLE) and `target.vendor` (tools only).
  1.2 (2026-11): `chain`, `follow.moved_m`, categories `ROGUE_AP`, `BLE_FLOOD`, `NEW_DEVICE` (firmware 0.7.0+).
  1.3 (2026-11): sensor `ieee802154`, `target.pan_id`, `target.short_addr`, `target.eui64`, `target.proto`
  (firmware 0.8.0+).
  1.4 (2026-11): tier `dongle`, `location.source` (firmware 0.10.0+). `time` and `location` can now come from the
  host on tiers without GPS.
  1.5 (2026-11): category `DEVICE` and confidence tier `seen` (firmware 0.11.0+): every other device heard.
  1.6 (2026-11): `sample` (firmware 0.13.0+): position samples of fixed cameras for `spy pinpoint`.
- Renaming or removing a key bumps the major version: `2.0`.
- Firmware before 0.3.0 wrote flat records (`dev, seq, t, lat, lon, src, type, id, rssi, msg`). `spy.py`,
  `ssdf.py` and the viewer upgrade them automatically and mark them `"legacy": true`.

## How a record is built

Single-board tiers build the record on the scanner. On Pro and Sweep the bridge (C3) sends the body of a
record over the internal UART as `DET,<json>` (sensor, category, label, confidence, signal, target, ...), and
the scanner adds the envelope (`ssdf`, `device`, `seq`, `time`, `uptime_s`, `location`) and writes it. So every
record in a log has the same envelope whichever board heard it. Link protocol: `firmware/lib/common/protocol.h`.
