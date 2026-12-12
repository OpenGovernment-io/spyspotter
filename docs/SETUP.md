# Setting up a Spy Spotter

Every Spy Spotter runs the same firmware for its model. Your settings (name, volume, Rayhunter
hotspot, upload details) are stored on the board itself, so you never edit code to set one up.

## The easy way: the setup page

1. Open **https://opengovernment.io/surveillance/setup/** in **Chrome or Edge** on a computer.
2. Plug the board in with a USB-C cable that carries data, and click **Install firmware**. The page sets up
   a **Dongle**, the only model with published firmware, so it doesn't ask which model you have. (A Logger,
   Pro or Sweep board that already runs its firmware still gets its own settings form when it connects.)
3. Click **Connect** (scanner board) and fill in the form: a name, volume, which categories to log and
   alert on, and for Pro/Sweep your Rayhunter hotspot's Wi-Fi name and password and up to three
   **Wi-Fi networks for uploading** (see below). **Save to device.**
4. Watch **Check it works**: GPS fix, SD card, bridge board and Rayhunter status update live.

Step 1 also asks **what you will use it with** (laptop, desktop, phone or tablet; Android or iPhone/iPad). The
choice stays in the browser. A computer or Android phone reaches the device over USB; an iPhone or iPad can't,
so for a Dongle the page ticks **Let a phone connect over Bluetooth** and, once saved, shows the pairing PIN
(docs/assembly/dongle.md 5.1). The pages use Bluetooth by themselves in a browser that has Web Bluetooth but no
Web Serial (Bluefy on an iPhone); `?bluetooth` in the address forces it in Chrome on a computer.

## Changing settings later: the settings page

**https://opengovernment.io/surveillance/config/** (Chrome or Edge) is for a device that already has its
firmware. Plug in the scanner board, click **Connect**, and change anything:

- **Quick settings**, saved the moment you flip them: **Silent mode** (no sound; lights and the log keep
  working), **Lights** (off for a dark device), **Screen** (Logger, Pro, Sweep).
- **Sound and lights**: volume, brightness, a test alert.
- **This device**: its name. **What to watch for**: log and alert per category, or back to the defaults.
- **Wi-Fi** (Pro, Sweep): the Rayhunter hotspot, up to three upload networks, the upload server and key.
- **GPS** (Logger, Pro, Sweep): the GPS module's speed, with a live reading so you can see which one works.
- **Is it working?**: GPS, SD card, bridge board, Rayhunter, records logged.
- **Back up and restore**: download the settings as JSON (never with passwords: the device doesn't give
  them out) and load them into this or another device. An SD-card `config.json` loads here too.
- **Restart** the device, or **reset** every setting (logs are kept).

Add `?demo=pro` (or `dongle`, `mini`, `logger`, `sweep`) to try it without a device.

Nothing you type is sent to a server: the page talks only to the USB device. It loads no third-party
code (the installer is served from the same site, and the server sends a policy that forbids anything
else), and passwords are never read back from the device; they show as "saved".

## Other ways

| Situation | Do this |
|---|---|
| Firefox, Safari, or scripting | `python tools/spy.py setup --port COM5` (asks questions), or with flags: `--name det-01 --volume 4 --rayhunter-ssid Orbic-1234 --rayhunter-pass` |
| No computer with Chrome (iPhone) | Setup page > **No USB? Use the SD card** > download `config.json`, copy it to the SD card, switch on. Or `spy setup --make-sd-file config.json --name det-01`. Logger, Pro, Sweep only. |
| Upload networks from the command line | `spy setup --port COM5 --upload-network HomeWiFi --upload-network PhoneHotspot` (asks each password; the list replaces the saved one, in order). `--no-upload-networks` forgets them all. Pro, Sweep. |
| Quiet a device from the command line | `spy setup --port COM5 --silent --no-leds --no-screen` (and `--no-silent`, `--leds`, `--screen` to undo) |
| GPS shows "No data" | `spy setup --port COM5 --gps-baud 9600` (or 38400; `0` = firmware default), then `--status` |
| Check or reset a device | `spy setup --port COM5 --status`, `--show`, `--test` (plays an alert), `--reset` |
| Stop alerts for your own device | `spy setup --port COM5 --ignore aa:bb:cc:dd:ee:ff` (adds to the list; `--unignore` removes). The settings page offers "Ignore the last device that alerted". |
| Find what just alerted | `spy setup --port COM5 --locate` (and `--no-locate`). On the device: short press of the button (Mini, Logger), hold the sweep button a second (Sweep). The Pro has no button for it yet. |
| Known-camera alerts | Copy `sites.bin` (from `spy sites`) to the SD card. `--no-sites` turns them off, `--site-radius 250` sets how close. Logger, Pro, Sweep. |
| Check a room for new devices | `spy setup --port COM5 --baseline` (learns for 3 minutes, then reports new nearby devices; `--no-baseline` stops). Also on the settings page. |
| Encrypt the log on the device | `spy keygen` once on your computer, then `spy setup --port COM5 --public-key <base64> --seal-log`. Read it later with `spy open`. `--no-seal-log` turns it off. |
| Newer signatures without new firmware | `spy sigs --port COM5` shows what the device uses; `--send signatures.bin` sends a signed update, `--remove` goes back to the built-in list. Or copy `signatures.bin` to the SD card. See `firmware/signatures/README.md`. |
| Vibration motor instead of the buzzer | `spy setup --port COM5 --vibrate` (see "Vibration" below) |

The SD-card file is applied at boot, then **deleted** so passwords don't stay on the card. The outcome
is written to `config-result.txt` on the card.

## Settings

| Key | Meaning | Default |
|---|---|---|
| `name` | Unit name in every record (`device.id`): 1-24 letters, digits, `-`, `_`. Until set, the device logs as `unnamed` and prints a setup reminder. | none |
| `volume` | 0-10, 0 = silent. Mini/Logger buzzer is simply on (1-10) or off (0). | 6 |
| `brightness` | LED brightness 5-255. | 40 |
| `silent` | `true` = no sound at all; lights, screen and the log carry on. Keeps `volume` for when you turn it off. The button's long press mutes too, until restart. | `false` |
| `leds` | `false` = lights stay dark, alerts included. | `true` |
| `screen` | `false` = the OLED is switched off (Logger, Pro, Sweep). | `true` |
| `gps_baud` | GPS module speed: 4800, 9600, 19200, 38400, 57600 or 115200; `0` = the firmware default (`GPS_BAUD` in `pins.h`, 38400). | `0` |
| `vibrate` | `true` = pulse a vibration motor on alerts and locate ticks, also in silent mode. See "Vibration" below. | `false` |
| `ignore` | Up to 16 MAC addresses that are never logged and never alert (your own camera, car, doorbell). The whole list is sent each time. Can't hold a tag that changes its address (AirTag). | none |
| `sites` | `false` = no alerts near known cameras from `sites.bin` on the SD card (Logger, Pro, Sweep). | `true` |
| `site_radius` | Meters from a known camera that alert: 50-1000. | `150` |
| `bluetooth` | `true` = a paired phone can use the device over Bluetooth LE, with the same lines as USB (Dongle, firmware 0.14.0+). Pairing needs `ble_pin`. Turning it off forgets paired phones. | `false` |
| `ble_pin` | Six-digit pairing PIN (shown by `get`, so the setup page can show it). `0` = make a new one, which forgets paired phones. Made automatically when `bluetooth` goes on. | none |
| `samples` | `true` = while moving past a fixed camera (`FLOCK`, `ALPR`, `ACOUSTIC`, `CRIME_CENTER`, `ROADSIDE`) with a position, also log a small sample record every 2 s / 15 m between its alerts, for `spy pinpoint` (SSDF 1.6 `sample`). Never alerts. Firmware 0.13.0+. | `true`; `false` on the Dongle and Mini (small flash log) |
| `seal_log` | `true` = the log file is encrypted to `recipient_pk` as it is written (any tier). Refused without a key, and the key can't be removed while it is on. If sealing can't start, nothing is written rather than plain text. | `false` |
| `log` | Categories written to the log. | all except `HACKING_GEAR`, `FLEET` |
| `alert` | Categories that also beep and light up. | same as `log` |
| `rayhunter_ssid`, `rayhunter_pass` | Your Rayhunter hotspot's Wi-Fi (Pro, Sweep). | none |
| `upload_networks` | Up to 3 `{"ssid","pass"}` Wi-Fi networks for encrypted upload, tried in order (Pro, Sweep). See below. | none |
| `upload_url`, `upload_user`, `upload_pass` | Your WebDAV server. | `https://opengovernment.io/surveillance/dav/device/`, `device` |
| `recipient_pk` | Your public key, the base64 line from `spy keygen`. Used for `seal_log` (any tier) and uploads (Pro, Sweep). | none |
| `contrib_seed`, `contrib_name`, `contrib_listed` | Sharing finds with the project, chosen at setup ("Share your finds"; [CONTRIBUTE.md](CONTRIBUTE.md)): the `seed`, anonymous ID (`name`) and `listed` of the contributor account. Every tier stores it; a Pro or Sweep (firmware 0.12.0) also uploads with it, a Dongle's phone sends for it. Reported on every tier since firmware 0.13.1 (before that only on Pro/Sweep). The seed is a secret: it is reported only as `contrib_set` and `contrib_id`. `""` stops sharing. Refused together with `seal_log`. The setup page and `spy setup --contribute` require an ID; the firmware still takes `""`. | none, `""`, `true` |

A password given as `""` clears it; leaving the key out keeps the saved one. Example `config.json`:

```json
{"name": "det-01", "volume": 4, "alert": ["FLOCK", "ALPR", "TRACKER", "CELL_SITE_SIMULATOR"],
 "rayhunter_ssid": "Orbic-1234", "rayhunter_pass": "your-hotspot-password"}
```

## Wi-Fi for uploading (Pro, Sweep)

Add the networks the device is regularly near, such as home Wi-Fi or your phone's hotspot. When one is in
range the bridge board joins it on its own and uploads the log, encrypted on the device with your public
key (`recipient_pk`, from `spy keygen`), to the WebDAV server in `upload_url`. Nothing is uploaded
without a public key. Mini and Logger don't upload: export their log over USB or from the SD card.

- Up to 3 networks, tried in the order listed. **2.4 GHz only** (the bridge is an ESP32-C3).
- Each `set` sends the whole list and replaces the saved one. A network without `"pass"` keeps the saved
  password if it was already known, otherwise it's an open network. Listing a name twice is an error.
- Passwords are never read back: the device reports `{"ssid": "...", "pass_set": true}`.
- **How it runs (firmware 0.12.0):** about every 15 minutes while something is waiting, the bridge listens for
  the saved networks' beacons (it sends nothing, so their names are never broadcast; a hidden network is not
  found), joins the first one in range, and sends the log in sealed batches of about 12 KB, each under a random
  file name. A batch is marked as sent only after the server stored it, so a failed upload is repeated. One
  round lasts at most a minute; Rayhunter is not polled during it (its warnings are read afterwards). Not in
  sweep mode. `spy setup --status` shows `upload`: bytes still waiting and how the last round went.
- A sealed log (`seal_log`) is uploaded as it is, sealed lines and all; `spy pull` opens both layers.
- With a contributor account on the device (`contrib_seed`, [CONTRIBUTE.md](CONTRIBUTE.md)) the same round also
  sends fixed-camera finds to the project's inbox. That needs no `recipient_pk` and no server password.
- **Status:** written and compiled, and the batch format is tested against `spy pull`; it has never run on
  hardware (joining Wi-Fi next to Bluetooth scanning, TLS memory on the ESP32-C3 and SD timing are unproven).

```json
{"upload_networks": [{"ssid": "HomeWiFi", "pass": "home-password"}, {"ssid": "PhoneHotspot"}],
 "recipient_pk": "<the base64 line from spy keygen>"}
```

## The USB protocol (for developers)

One JSON object per line at 115200 baud to the **scanner** board; one reply line starting `#CFG `.
SSDF readers skip `#` lines, so replies never end up in logs.

The device also prints, unasked: every record as a bare JSON line, `#ALERT <CATEGORY> <text>` each time it
alerts (a test alert too; `NEAR` = a known camera from `sites.bin`), and `#WARN ...` for problems. The log
viewer's live feed (https://opengovernment.io/surveillance/viewer/, **Connect device**) and `spy live` show them.

| Send | Reply |
|---|---|
| `{"cmd":"hello"}` | board, tier, firmware, `configured`, features (`has`: gps, sd, screen, bridge, rayhunter, subghz, leds, `sound`: buzzer/speaker), `gps_default_baud`, category list |
| `{"cmd":"get"}` | `settings` (secrets as `*_set: true/false`) |
| `{"cmd":"set","settings":{...}}` | `ok`, or `error` (nothing is changed if any value is invalid) |
| `{"cmd":"status"}` | GPS (`chars` 0 = no data; `good` 0 with many `chars` = wrong `baud`), SD, bridge, Rayhunter, `muted` (button), record count, last event. Firmware 0.6.0 adds `selftest` (each part `true`/`false`, `ok`), `last_mac`, `locating`, `known_sites` (rows in `sites.bin`) |
| `{"cmd":"test","category":"FLOCK"}` | plays that category's alert |
| `{"cmd":"baseline"}` | toggles baseline mode (`"on": true/false` sets it); replies `baseline`: `off`, `learning` or `watching`. `status` adds `baseline_known`, `baseline_left_s`, `sealed`, and while baseline mode runs `ieee154` (`frames`, `dropped`, `devices`, `networks`: what the Zigbee / Thread listener heard) |
| `{"cmd":"sigs","op":"begin","size":N}`, then `{"op":"data","b64":"..."}` pieces, then `{"op":"end"}` | sends a signed `signatures.bin`; `end` replies `ok` or `error` (the old signatures stay). `{"op":"remove"}` returns to the built-in ones; `{"op":"info"}` and `status` report `signatures`: `version`, `bundle`, `count`, `built_in`, `updates` |
| `{"cmd":"fix","t":1795010587,"lat":41.3072,"lon":-72.920133,"acc":12}` | firmware 0.10.0, tiers without GPS (Dongle, Mini; `hello` has `hostfix: true`): the host's clock (`t`, unix seconds) and position (`acc` = accuracy in meters, optional). The device stamps its records with them (`location.source: "host"`) and uses the position for the tracker gate. Send it every few seconds (the viewer page does, every 4): a position is dropped 20 s after the last one, and at once by a `fix` without `lat`/`lon`. The clock keeps running until power-off. Replies `position`, `clock`; `status` has the same under `host_fix`. Tiers with GPS answer with an `error` |
| `{"cmd":"locate"}` | toggles locate mode on the last device that alerted (`"on": true/false` sets it); replies `locating`, or `error` if nothing has alerted yet |
| `{"cmd":"reset"}` / `{"cmd":"reboot"}` | clears settings / restarts |

The scanner passes the bridge's settings over the internal UART (`CFG,<json>`, see
`firmware/lib/common/protocol.h`). The bridge's own USB port answers `hello` with a message pointing
to the scanner. Settings live in NVS (`firmware/lib/common/settings.h`); they survive firmware updates
unless you choose "erase" when installing. Firmware 0.5.0 stores them as blob version 2 (adds `silent`,
`leds`, `screen`, `gps_baud`) and keeps everything saved by 0.4.x. Firmware 0.6.0 stores blob version 3
(adds `ignore`, `vibrate`, `sites`, `site_radius`) and keeps everything saved by 0.4.x and 0.5.x. New fields
go at the end of `cfg::Settings` so `cfg::load()` can migrate shorter blobs. Firmware 0.7.0 stores blob
version 4 (adds `seal_log`). Firmware 0.12.0 stores blob version 6 (adds the contributor account), 0.13.0 version 7 (adds `samples`), 0.14.0 version 8 (adds `bluetooth`, `ble_pin`). `hello` reports `pubkey`: the device's log-signing key, made on first boot and
kept through a settings reset.

## Firmware 0.6.0 behaviour (compiles; not yet run on hardware)

- **Self-test.** About 6 seconds after power-on the device writes one `STATUS` record labelled `Self-test`
  (`ok`, or `failed: gps sd ...`), shows green or red on the lights for a moment, and puts `CHECK: ...` on the
  screen if something is missing. It checks the SD card (write and read back), the screen, GPS data arriving,
  the bridge answering and its ADC and audio, and the sub-GHz radio. There is no battery warning: no pin is
  free to measure it.
- **Locate mode.** Follows the last device that alerted. A Wi-Fi target: the scanner stays on its channel and
  also listens to its data frames. A BLE target on Pro/Sweep: the bridge reports its signal. Ticks get faster
  and higher as the signal gets stronger; a slow low tick means it isn't heard. Ends after 2 minutes. Nothing
  is transmitted. A BLE device that changes its address is lost when it does.
- **Known cameras.** With `sites.bin` on the card and a GPS fix, the device alerts once per approach when a
  mapped camera is within `site_radius` (again after you have been more than twice that far away). The sound
  is its own (`/sounds/NEAR.wav` on the bridge, one low beep on a buzzer). Nothing is logged for these.
- **Trackers.** With a GPS fix, a tracker must also have travelled 300 m with you before the follow alert,
  on top of 3 sightings over 30 minutes. Without a position (no fix; a Mini or Dongle that no phone is giving its location) the time rule alone applies.

### Vibration

`vibrate` makes the alert output switch a small coin motor. Drive the motor through an N-channel MOSFET
(AO3400: gate to the pin through 100 ohm, 100 k gate to ground, a diode across the motor), never straight
from the pin.

| Tier | Motor pin |
|---|---|
| Mini, Logger | the buzzer pin (scanner D0): fit the motor circuit in place of the buzzer |
| Pro | bridge D10 (free until the carrier board); the speaker stays |
| Sweep | none free: waits for the carrier board |

The case has no motor holder yet.
