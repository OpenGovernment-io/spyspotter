# Using Spy Spotter data with other tools

Everything starts from the SSDF log ([DATA_FORMAT.md](DATA_FORMAT.md)). `tools/spy.py` turns it into what
other tools read, and the viewer shows it on a map without installing anything.

```bash
pip install -r tools/requirements.txt
python tools/spy.py --help
```

## Quick start

| I want to... | Do this |
|---|---|
| See my log on a map | Open https://opengovernment.io/surveillance/viewer/log.html and drag `log.jsonl` onto the page. |
| Get the Mini's log off the device | `python tools/spy.py dump --port COM5 -o mini.jsonl` |
| Keep everything in one place | `python tools/spy.py import E:\log.jsonl` (SD card), then `export` |
| Open it in Google Earth | `python tools/spy.py convert log.jsonl --to kml` |
| Open it in QGIS, Excel or uMap | `--to geojson` or `--to csv` |
| Get phone alerts | `python tools/spy.py live --port COM5 --ntfy https://ntfy.sh/<secret-topic>` |
| Add it to Home Assistant | `python tools/spy.py live --port COM5 --mqtt homeassistant.local --homeassistant` |
| Publish a camera map | `python tools/spy.py export-public --exclude LAT,LON,500` |
| Suggest cameras to DeFlock | `python tools/spy.py export-osm`, then review in JOSM |

Find the port: Windows Device Manager (Ports: COM5), macOS `ls /dev/cu.usbmodem*`, Linux `/dev/ttyACM0`.
Several formats at once: `--to kml,gpx,csv`.

## Formats

| Format | Command | Opens in | Contains |
|---|---|---|---|
| SSDF JSONL | `--to jsonl` | anything, `jq`, the viewer | everything (private) |
| CSV | `--to csv` | Excel, LibreOffice, Google Sheets, pandas | one row per detection (private) |
| GeoJSON | `--to geojson` | QGIS, uMap, geojson.io, Leaflet, Mapbox | located detections (private) |
| KML | `--to kml` | Google Earth, Google My Maps, Marble | placemarks in folders by category, with times (private) |
| GPX | `--to gpx` | OsmAnd, Gaia, Garmin BaseCamp, JOSM | your track plus a waypoint per detection (private) |
| WiGLE CSV 1.6 | `--to wigle` | wigle.net upload, WiGLE app, Kismet tools | Wi-Fi + BLE devices with MACs (see below) |
| rfparty | `--to rfparty` | rfparty.xyz | GPX track + LokiJS scan DB of BLE devices (experimental) |
| Public GeoJSON | `export-public` | opengovernment.io map, any web map | approximate fixed-camera locations only |
| OSM (JOSM) | `export-osm` | JOSM, then OpenStreetMap / DeFlock | candidate surveillance nodes for review |

## Tool notes

**Google Earth / My Maps.** Import the `.kml`. Folders are per category; the time slider works because each
placemark has a timestamp.

**QGIS.** Layer > Add Vector Layer > the `.geojson`. Style by `category`; `rssi_dbm` makes a good size rule.

**WiGLE.** wigle.net accepts the CSV under Uploads. Uploading **publishes** the MACs and, implicitly, where you
drove. That is fine for a Flock camera and not fine for a stranger's AirTag: filter first (e.g. convert only a
file you have trimmed to the categories you mean to share). Spy Spotter only logs devices that matched a
signature, so this is not a general wardriving log.

**rfparty.** [rfparty.xyz](https://rfparty.xyz) (Apache-2.0) maps BLE devices along a GPX track. Choose
`track.gpx` as the GPX file and `scan.db.json` as the scan DB from the `_rfparty` folder. Our records only hold
signature-matched devices, and only the manufacturer ID (not the full payload), so rfparty's Apple Continuity
decoding has less to work with. Marked experimental: tested against LokiJS 1.5, not yet in the live site.

**DeFlock / OpenStreetMap.** [DeFlock](https://deflock.me) maps ALPRs as OSM nodes tagged
`man_made=surveillance` + `surveillance:type=ALPR` (+ `manufacturer=Flock Safety`); gunshot sensors use
`surveillance:type=gunshot_detector`. `export-osm` writes new nodes with those tags and a `fixme`. The position
is where the detector heard the device, often 30-100 m off, so open the file in JOSM, compare with existing
DeFlock nodes and street-level imagery, move each node to the real pole, and only then upload. Never upload
in bulk: OSM's automated-edits code of conduct applies, and a wrong node hurts DeFlock's credibility.

**What is already mapped.** `spy osm-fetch --bbox WEST,SOUTH,EAST,NORTH` asks the Overpass server for the
ALPR and gunshot-detector nodes in that box and caches them in `~/.spyspotter/cache/osm/`. Then
`spy export-osm --skip-mapped` leaves out any of your sites with a node of the same kind within 50 m
(`--within`) and prints how many are new. The box is the only thing sent, so make it wider than the area
you care about, or use `--from FILE` with Overpass JSON or GeoJSON you got another way. The data is
(c) OpenStreetMap contributors under the ODbL; it stays on your machine.

**Known-camera file for the device.** `spy sites --from cameras.geojson --osm -o sites.bin` builds the
file a detector with GPS and an SD card will read for proximity alerts (firmware support is planned, not
in 0.5.1). Format: `tools/sites.py`. It can hold your own unreviewed finds, so treat it as private.

**Pinpointing a camera.** `spy pinpoint log.jsonl [-o spots.geojson]` estimates where each fixed camera
(FLOCK and ALPR by default; `--categories` takes only fixed-infrastructure ones) actually is, from how its
signal strength changed as you moved past it, instead of where you were when it was loudest. It fits a
path-loss model (`--n`, 2.7 by default) to every sighting of the same MAC, pooled across passes and days, and
gives a position, a +/- radius and the device's apparent strength at 1 m. It needs 4 sightings spread over
30 m or more; the firmware logs a device at most once a minute, so one drive-by often isn't enough: walk past,
or pass it on two different streets. It says when the samples lie on one straight line (which side of the road
is a guess) or don't surround the camera (more a direction than a place). The radius holds for the model,
not for walls and reflections: check against street imagery before mapping anything. Output is private: it
comes from your track and keeps MACs. Code: `tools/pinpoint.py`.

**Reports and records requests.** `spy report log.jsonl` writes one self-contained HTML page (add
`--pdf FILE`; needs Playwright): detections by kind, suspected fixed sites with a sketch map, other events,
and how to read them. It is private; `--redact` drops the route, the device name and every identifier,
rounds positions and gives months only. `spy request log.jsonl` lists the same numbered sites, and
`--site N --agency "..." [--state ct]` fills a public-records request draft from `docs/templates/`. The
drafts are starting points, not legal advice: check the law cited and the agency before sending.

**ntfy.** Any ntfy topic URL (ntfy.sh or self-hosted). Pick an unguessable topic name: anyone who
knows it can read the alerts. Trackers, Rayhunter warnings and deauth bursts are sent as high priority.

**Home Assistant / MQTT.** `--homeassistant` publishes MQTT discovery configs, so a device appears with a
"Last detection" sensor and an "Alert" binary sensor (on for 60 s after each detection). Raw records go to
`spyspotter/<device>/detection`. Set `MQTT_PASSWORD` in the environment with `--mqtt-user`.

**Webhooks (Node-RED, n8n, Zapier, IFTTT, Discord via a relay).** `--webhook URL` POSTs each detection as
SSDF JSON.

**Rayhunter.** The Pro and Sweep bridge polls Rayhunter over Wi-Fi and logs its warnings as
`CELL_SITE_SIMULATOR` records, so they appear in every format above. Rayhunter keeps its own full recordings;
the record's `detail` names the recording to look up in Rayhunter's web UI.

**Your own code.** SSDF is plain JSON Lines with a published schema; see the examples in DATA_FORMAT.md.

## What leaves your computer

- Converting, the viewer and `export` run locally. The viewer fetches the Leaflet library and map tiles; the
  tile server sees which area you look at (untick "basemap" to stop that).
- `live` forwards the record without its location and without the detected device's MAC/SSID/name; add
  `--share-location` / `--share-identifiers` to include them. ntfy gets a one-line summary.
- `export-public` and `export-osm` only ever contain fixed infrastructure, rounded to ~11 m, clustered, with
  month-level dates. They refuse other categories. Use `--exclude` around home and work.
