# Contributing detections (anonymous accounts and leaderboard)

Anyone with a Spy Spotter can send their fixed-camera detections to the project for the public map. There
is no sign-up, no e-mail and no password.

## For contributors

**Sharing is opt-in and chosen per device, when you set it up.** On the
[setup page](https://opengovernment.io/surveillance/setup/), step 3 has **Share your finds** (off by default):

1. **Tick it and pick your anonymous ID**: a name only you use, not your real name (3-24 letters, digits,
   spaces, `_ . -`; "anon" is not an ID). Your finds are counted under it, shown with a 4-character tag from
   your key, e.g. `elm-street-watch #k2dv`. You can also choose to be left off the leaderboard.
2. **Save to device.** The first time, the page makes a key in your browser (no e-mail, no password). Its
   fingerprint (16 characters) is your account. The key goes onto the device (stored like a password: it is
   never read back over USB, only "set" and the fingerprint) and stays in the browser, and the browser
   remembers that this device shares. **Keep the key file** that downloads: it is the only copy outside that
   browser. Every device you set up from the same browser shares under the same ID.
3. **Send.** A Dongle's finds go from the [viewer page](https://opengovernment.io/surveillance/viewer/) on the
   phone it is plugged into ("Sending straight from a device" below). A Logger's log goes through the
   **upload page** (https://opengovernment.io/surveillance/upload/): choose `log.jsonl` from the SD card; it shows
   how many fixed-infrastructure detections will be sent and how many records stay on your computer. A Pro or
   Sweep sends by itself over your upload Wi-Fi.

Only records from devices set up to share go, whichever way they are sent: the viewer and the upload page
check each record's `device.id` against the devices this browser set up with sharing on, and leave the rest
on your computer. Turning **Share your finds** off at setup takes the account off the device (the key stays in
the browser for your other devices). Renaming a device on the setup page keeps it sharing.

**Unique IDs.** The setup page refuses an ID that the published leaderboard already shows under another
account (it compares in the page; the ID isn't sent). The leaderboard lists only contributors with confirmed
finds, so that check can't see everyone: when two accounts use the same ID (in any case), the account whose
first upload reached the server first keeps it, and the other is shown as `anon #tag` until it picks another.

**Command line**, same account format:

```bash
python tools/spy.py account --new --name "Elm St watch"
```

```bash
python tools/spy.py setup --port COM5 --contribute
```

```bash
python tools/spy.py upload E:\log.jsonl
```

`--new` needs `--name`: the CLI has no "anon" either. `--contribute` puts the account on the device and `upload`
sends; both refuse an account without an ID. (The CLI's `upload` doesn't check which device a record came from:
it sends the fixed-infrastructure records of the files you give it.) Other options: `account` shows your
account. `--name X` changes your ID. `--unlisted` / `--listed` choose whether the leaderboard shows you.
`--export FILE` writes a backup. `--restore FILE` loads a backup or the setup page's key file. Changes reach the
leaderboard with your next upload.

### What is sent and who can read it

- **Only fixed infrastructure**: `FLOCK`, `ALPR`, `ACOUSTIC`, `CRIME_CENTER`, `ROADSIDE` records that have a
  position (the same list `export-public` allows). Each is the full SSDF record, including the time, position,
  signal strength and the equipment's broadcast identifier, which reviewers use to confirm the site. Trackers,
  phones, glasses, radios, body cameras, drones, Rayhunter warnings and sensor readings are **not sent**.
- Each batch is **sealed** with the project's public key (libsodium sealed box), so the server stores only
  ciphertext and only the project's offline key opens it. It is **signed** with your account key, so nobody
  can upload in your name.
- The server sees your **IP address** and the time of the upload, like any website. Use Tor or a VPN if that
  matters to you.
- The project uses your detections to place points on the public map (approximate positions, month-level
  dates, after a person checks each point: [DATA_POLICY.md](DATA_POLICY.md)). It never publishes your route.

### Lost key

There is no recovery. Turn sharing on again at setup to make a new account; finds already credited stay with
the old one. Accounts made on the upload page before sharing moved to device setup keep working: give one an ID
("Change ID" on the upload page, or `spy account --name`) and connect each device on the setup page once.

## The leaderboard

https://opengovernment.io/surveillance/leaderboard/ ranks contributors by **finds**. A find is one **confirmed
site** (a point in the reviewed, published `cameras.geojson`), credited to the contributor whose upload with a
detection of it within 150 m **reached the server first**.

- **Server time, not device time.** Records carry the device's own clock, which anyone can set, so the order
  comes from when the upload arrived (the WebDAV file time). Back-dating a log can't steal a find.
- **The project's own devices compete but don't score.** If a project device saw a site first (by record
  time), nobody gets that find.
- **Only confirmed sites count.** Uploading the public map back to the project earns nothing: those sites
  already belong to whoever found them.
- **Published:** the anonymous ID, a 4-character tag from the account fingerprint (so names can't be copied), and the
  number of finds. Also the total number of confirmed sites, finds, and finds by unlisted contributors. **Not
  published:** areas, routes, dates per contributor, account ids.

## Sending straight from a device

**Dongle (through the phone or computer it is plugged into).** The board has no internet of its own; the
[viewer page](https://opengovernment.io/surveillance/viewer/) sends for it. Once the page holds fixed-camera
detections (from **Connect**, or a log file opened in it), a **Share with the community** bar appears at the
bottom of its panel, with a **Review and share N finds** button once some of them have a position. It counts and sends only finds from Dongles set up with
**Share your finds** from the same browser (otherwise it says to turn sharing on at setup), uses the account
made there, never sends pinpoint samples, and builds the same sealed, signed batches as `spy upload`.
Before anything is sent it lists the finds, one row per thing heard (category + address), each with a tick box.
Rows the page doubts start unticked, with the reason: the same address heard 1 km or more apart (a fixed camera
can't move: probably a vehicle or something carried), or only one clue matched and that clue isn't strong by
itself (not a factory-default address, and the IEEE assigns the address block to someone other than the maker
on the label, e.g. Liteon for "Flock MAC"). Unticked rows are remembered in the browser as not a camera
and not offered again; the next review still lists them, unticked, to undo. The vendor names come from
`viewer/oui.tsv` (site built with `--oui`); without it the second check can't tell Flock's own block
`b4:1e:52` from a module maker's, and flags every one-clue find. The
page remembers what it sent, so pressing it again sends only new finds. A Dongle's records have a position only
while "send my location to the device" is ticked in the viewer; without one they are never sent. Checked with a
local stand-in for the inbox, not yet from a phone against the live site.

**Pro and Sweep (firmware 0.12.0, written and compiled, never run on hardware).** With a contributor account
on the device and at least one upload network saved, the bridge board sends the finds by itself when that
network is in range:

```bash
python tools/spy.py setup --port COM5 --contribute --upload-network HomeWiFi
```

or **Share your finds** on the setup page (the usual way), or **Contribute to the public map** on the
[settings page](https://opengovernment.io/surveillance/config/).
`--no-contribute` / **Stop contributing** takes the account off and deletes the finds still waiting on the SD
card. The account key is stored on the device and is never read back over USB (only the account id). While it
is set, the scanner keeps a copy of each fixed-infrastructure record that has a position, without the hash
chain, in `/contrib.jsonl` on the SD card; the file is deleted once everything in it has been sent. It is not
available together with `seal_log`. The project key and inbox address are fixed in the firmware
(`firmware/lib/common/upload.h`). How the bridge uploads: [SETUP.md](SETUP.md), "Wi-Fi for uploading".
