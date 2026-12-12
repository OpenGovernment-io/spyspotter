"""
exporters.py - turn SSDF records into the formats other tools read.

Private (they show where you were): jsonl, csv, geojson, kml, gpx, wigle, rfparty.
Public (fixed infrastructure only, clustered, no identifiers): public_geojson, osm.

Every writer takes a list of normalized SSDF dicts (ssdf.load) and an output path, and returns a short
summary string. See docs/INTEGRATIONS.md for what each target tool does with the file.
"""
import csv
import datetime as dt
import json
import math
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

import ssdf

APP = "SpySpotter"
APP_VERSION = "0.3.0"


def _ts(r):
    return r.get("time") or ""


def _located(recs):
    return [r for r in recs if ssdf.latlon(r)]


def _sorted(recs):
    return sorted(recs, key=lambda r: (_ts(r), r["device"]["id"], r["seq"]))


def haversine_m(a, b):
    R = 6371000.0
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


# ======================================================================== private formats
def to_jsonl(recs, out):
    with open(out, "w", encoding="utf-8") as f:
        for r in _sorted(recs):
            f.write(json.dumps(r, separators=(",", ":"), ensure_ascii=False) + "\n")
    return f"{len(recs)} SSDF records"


CSV_COLS = ["device", "seq", "time", "lat", "lon", "sensor", "category", "label", "confidence_tier", "weight",
            "rssi_dbm", "channel", "band_ghz", "mac", "vendor", "ssid", "name", "mfr_id", "signature", "detail"]


def flat(r):
    loc = r.get("location") or {}
    c, s, t = r.get("confidence") or {}, r.get("signal") or {}, r.get("target") or {}
    return {"device": r["device"]["id"], "seq": r["seq"], "time": r.get("time"), "lat": loc.get("lat"),
            "lon": loc.get("lon"), "sensor": r["sensor"], "category": r["category"], "label": r.get("label"),
            "confidence_tier": c.get("tier"), "weight": c.get("weight"), "rssi_dbm": s.get("rssi_dbm"),
            "channel": s.get("channel"), "band_ghz": s.get("band_ghz"), "mac": t.get("mac"),
            "vendor": (t.get("vendor") or {}).get("name"), "ssid": t.get("ssid"),
            "name": t.get("name"), "mfr_id": t.get("mfr_id"), "signature": (r.get("signature") or {}).get("id"),
            "detail": r.get("detail")}


def to_csv(recs, out):
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, CSV_COLS)
        w.writeheader()
        for r in _sorted(recs):
            w.writerow(flat(r))
    return f"{len(recs)} rows"


def to_geojson(recs, out):
    feats = []
    for r in _sorted(_located(recs)):
        lat, lon = ssdf.latlon(r)
        props = {k: v for k, v in flat(r).items() if v is not None and k not in ("lat", "lon")}
        props["title"] = ssdf.title(r)
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": props})
    Path(out).write_text(json.dumps({"type": "FeatureCollection", "features": feats}, indent=1))
    return f"{len(feats)} located detections"


_KML_COLOR = {"FLOCK": "ff1020ff", "ALPR": "ff1020ff", "ACOUSTIC": "ff1020ff", "CRIME_CENTER": "ff1020ff",
              "CELL_SITE_SIMULATOR": "ff0000ff", "TRACKER": "ff00a0ff", "GLASSES": "ff00a0ff", "SKIMMER": "ff00a0ff"}


def to_kml(recs, out):
    rows = [r for r in _sorted(_located(recs)) if ssdf.is_detection(r)]
    cats = sorted({r["category"] for r in rows})
    k = ['<?xml version="1.0" encoding="UTF-8"?>', '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
         "<name>Spy Spotter detections (private)</name>"]
    for c in cats:
        k.append(f'<Style id="{c}"><IconStyle><color>{_KML_COLOR.get(c, "ffff7020")}</color></IconStyle></Style>')
    for c in cats:
        k.append(f"<Folder><name>{escape(ssdf.CATEGORY_TEXT.get(c, c))}</name>")
        for r in (x for x in rows if x["category"] == c):
            lat, lon = ssdf.latlon(r)
            f = flat(r)
            desc = " | ".join(f"{a}: {f[a]}" for a in ("time", "sensor", "rssi_dbm", "confidence_tier", "mac", "vendor", "detail")
                              if f.get(a) is not None)
            when = f"<TimeStamp><when>{escape(r['time'])}</when></TimeStamp>" if r.get("time") else ""
            k.append(f"<Placemark><name>{escape(ssdf.title(r))}</name><description>{escape(desc)}</description>{when}"
                     f"<styleUrl>#{c}</styleUrl><Point><coordinates>{lon},{lat}</coordinates></Point></Placemark>")
        k.append("</Folder>")
    k.append("</Document></kml>")
    Path(out).write_text("\n".join(k), encoding="utf-8")
    return f"{len(rows)} placemarks in {len(cats)} folders"


def _gpx_track(recs):
    """Track points from every located, timed record (status records included: they carry the path)."""
    pts, last = [], None
    for r in _sorted(_located(recs)):
        if not r.get("time"):
            continue
        p = (ssdf.latlon(r), r["time"])
        if p != last:
            pts.append(p)
            last = p
    return pts


def to_gpx(recs, out, waypoints=True):
    g = ['<?xml version="1.0" encoding="UTF-8"?>',
         f'<gpx version="1.1" creator="{APP} {APP_VERSION}" xmlns="http://www.topografix.com/GPX/1/1">']
    n_wpt = 0
    if waypoints:
        for r in _sorted(_located(recs)):
            if not ssdf.is_detection(r):
                continue
            lat, lon = ssdf.latlon(r)
            t = f"<time>{escape(r['time'])}</time>" if r.get("time") else ""
            g.append(f'<wpt lat="{lat}" lon="{lon}">{t}<name>{escape(ssdf.title(r))}</name>'
                     f"<type>{r['category']}</type></wpt>")
            n_wpt += 1
    track = _gpx_track(recs)
    g.append(f"<trk><name>{APP} track</name><trkseg>")
    for (lat, lon), t in track:
        g.append(f'<trkpt lat="{lat}" lon="{lon}"><time>{escape(t)}</time></trkpt>')
    g.append("</trkseg></trk></gpx>")
    Path(out).write_text("\n".join(g), encoding="utf-8")
    return f"{n_wpt} waypoints, {len(track)} track points"


def to_wigle(recs, out, device="spy-spotter"):
    """WiGLE CSV 1.6 (https://api.wigle.net/csvFormat.html). Wi-Fi and BLE records that carry a MAC.

    Uploading to wigle.net makes these MACs public: it is your call, and DATA_POLICY says think first.
    """
    rows = [r for r in _sorted(_located(recs)) if ssdf.mac(r) and r["sensor"] in ("wifi", "ble") and r.get("time")]
    with open(out, "w", newline="", encoding="utf-8") as f:
        f.write(f"WigleWifi-1.6,appRelease={APP_VERSION},model={APP},release={APP_VERSION},device={device},"
                f"display=none,board=esp32,brand={APP},star=Sol,body=3,subBody=0\n")
        w = csv.writer(f)
        w.writerow(["MAC", "SSID", "AuthMode", "FirstSeen", "Channel", "RSSI", "CurrentLatitude", "CurrentLongitude",
                    "AltitudeMeters", "AccuracyMeters", "RCOIs", "MfgrId", "Type"])
        for r in rows:
            lat, lon = ssdf.latlon(r)
            t, s = r.get("target") or {}, r.get("signal") or {}
            first = r["time"].replace("T", " ").rstrip("Z")[:19]
            acc = (r.get("location") or {}).get("accuracy_m") or 10
            if r["sensor"] == "wifi":
                w.writerow([t["mac"], t.get("ssid", ""), "[ESS]", first, s.get("channel", 0), s.get("rssi_dbm", -100),
                            lat, lon, 0, acc, "", "", "WIFI"])
            else:
                w.writerow([t["mac"], t.get("name", ""), "Misc [LE]", first, 0, s.get("rssi_dbm", -100),
                            lat, lon, 0, acc, "", t.get("mfr_id", ""), "BLE"])
    return f"{len(rows)} WiGLE rows (Wi-Fi + BLE with a MAC and GPS fix)"


def _loki_collection(name, docs):
    data = []
    for i, d in enumerate(docs, 1):
        d = dict(d)
        d["$loki"] = i
        d["meta"] = {"revision": 0, "created": 0, "version": 0}
        data.append(d)
    return {"name": name, "unindexedSortComparator": "js", "defaultLokiOperatorPackage": "js", "_dynamicViews": [],
            "uniqueNames": [], "transforms": {}, "rangedIndexes": {}, "data": data, "idIndex": list(range(1, len(data) + 1)),
            "maxId": len(data), "_dirty": True, "_nestedProperties": [], "transactional": False, "asyncListeners": False,
            "disableMeta": False, "disableChangesApi": True, "disableDeltaChangesApi": True, "cloneObjects": False,
            "cloneMethod": "deep", "changes": [], "dirtyIds": [], "isIncremental": False,
            "binaryIndices": {},          # no indices: Loki would trust empty ones; rfparty only iterates this DB
            "constraints": None, "objType": name, "adaptiveBinaryIndices": True, "autoupdate": False,
            "serializableIndices": True, "cachedIndex": None, "cachedBinaryIndex": None, "cachedData": None,
            "ttl": {"age": None, "ttlInterval": None, "daemon": None}}


def to_rfparty(recs, out_dir):
    """rfparty.xyz session (EXPERIMENTAL): a GPX track plus a LokiJS scan DB of the BLE detections.

    Open https://rfparty.xyz (or the rfparty-xyz app), pick track.gpx as the GPX file and
    scan.db.json as the scan database. rfparty places each device on the track by its timestamps.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    to_gpx(recs, out / "track.gpx", waypoints=False)
    devs = {}
    for r in _sorted(recs):
        m = ssdf.mac(r)
        if r["sensor"] != "ble" or not m or not r.get("time"):
            continue
        ms = int(dt.datetime.fromisoformat(r["time"].replace("Z", "+00:00")).timestamp() * 1000)
        t = r.get("target") or {}
        d = devs.setdefault(m, {"address": m, "addressType": "unknown", "connectable": False,
                                "advertisement": {"localName": t.get("name"), "serviceUuids": [], "txPowerLevel": None},
                                "seen": [], "spyspotter": {"category": r["category"], "label": ssdf.title(r)}})
        for u in t.get("services") or []:
            if u not in d["advertisement"]["serviceUuids"]:
                d["advertisement"]["serviceUuids"].append(u)
        if t.get("mfr_id") is not None and "manufacturerData" not in d["advertisement"]:
            mid = int(t["mfr_id"])
            d["advertisement"]["manufacturerData"] = {"type": "Buffer", "data": [mid & 255, mid >> 8]}
        d["seen"].append({"timestamp": ms, "rssi": ssdf.rssi(r)})
    db = {"filename": "scan.db.json", "collections": [_loki_collection("ble", devs.values()),
                                                       _loki_collection("wifi", []),
                                                       _loki_collection("homeState", [])],
          "databaseVersion": 1.5, "engineVersion": 1.5, "autosave": False, "autosaveInterval": 5000,
          "autosaveHandle": None, "throttledSaves": True, "options": {"serializationMethod": "normal",
                                                                     "destructureDelimiter": "$<\n"},
          "persistenceMethod": None, "persistenceAdapter": None, "verbose": False, "events": {}, "ENV": "NODEJS"}
    (out / "scan.db.json").write_text(json.dumps(db))
    return f"{len(devs)} BLE devices -> {out}/scan.db.json + track.gpx (experimental)"


# ======================================================================== public formats
def clusters(recs, categories, radius=100, min_hits=2, exclude=()):
    """PRIVATE: repeat detections grouped into sites, at full precision (exact centroid and times, labels,
    hit counts). Used by spy report / request / sites. Anything published goes through public_clusters,
    which reduces this to rounded positions and months."""
    cats = {c.upper() for c in categories}
    rows = [r for r in _located(recs) if r["category"] in cats and r.get("time") and not ssdf.is_sample(r)]   # a sample is no extra hit
    rows = [r for r in rows if not any(haversine_m(ssdf.latlon(r), c) <= rad for c, rad in exclude)]
    rows.sort(key=lambda r: -(ssdf.rssi(r) if ssdf.rssi(r) is not None else -100))
    found = []
    for r in rows:
        p = ssdf.latlon(r)
        w = 10 ** (((ssdf.rssi(r) if ssdf.rssi(r) is not None else -90) + 100) / 20)   # stronger = closer
        for c in found:
            if c["category"] == r["category"] and haversine_m(p, c["seed"]) <= radius:
                break
        else:
            c = {"category": r["category"], "seed": p, "pts": [], "days": set(), "times": [], "labels": set(),
                 "rssi": [], "macs": set()}
            found.append(c)
        c["pts"].append((p[0], p[1], w)); c["days"].add(r["time"][:10]); c["times"].append(r["time"])
        if r.get("label"):
            c["labels"].add(r["label"])
        if ssdf.rssi(r) is not None:
            c["rssi"].append(ssdf.rssi(r))
        if ssdf.mac(r):
            c["macs"].add(ssdf.mac(r))
    out = []
    for c in found:
        if len(c["pts"]) < min_hits and len(c["days"]) < 2:
            continue                                   # one-off hits are often false positives
        W = sum(p[2] for p in c["pts"])
        out.append({"category": c["category"],
                    "lat": sum(p[0] * p[2] for p in c["pts"]) / W,
                    "lon": sum(p[1] * p[2] for p in c["pts"]) / W,
                    "first": min(c["times"]), "last": max(c["times"]), "days": sorted(c["days"]),
                    "hits": len(c["pts"]), "labels": sorted(c["labels"]), "macs": sorted(c["macs"]),
                    "rssi_max": max(c["rssi"]) if c["rssi"] else None})
    return out


def public_clusters(recs, categories=ssdf.PUBLIC_DEFAULT, radius=100, min_hits=2, exclude=()):
    """Approximate locations of fixed infrastructure. Leaves out your track, exact times, identifiers,
    trackers, Rayhunter events and anything inside an exclude zone ((lat, lon), radius_m)."""
    cats = {c.upper() for c in categories}
    bad = cats - ssdf.PUBLIC_ALLOWED
    if bad:
        raise ValueError(f"refusing to publish {sorted(bad)}: only fixed infrastructure "
                         f"{sorted(ssdf.PUBLIC_ALLOWED)} may be public")
    return [{"category": c["category"], "lat": round(c["lat"], 4), "lon": round(c["lon"], 4),   # 4 dp ~ 11 m
             "first_seen": c["first"][:7], "last_seen": c["last"][:7], "days": len(c["days"])}
            for c in clusters(recs, cats, radius, min_hits, exclude)]


def to_public_geojson(clusters, out, radius=100, with_counts=False):
    feats = []
    for c in clusters:
        props = {"kind": ssdf.CATEGORY_TEXT[c["category"]] + ", suspected", "category": c["category"],
                 "first_seen": c["first_seen"], "last_seen": c["last_seen"], "location_accuracy_m": radius,
                 "method": "Wi-Fi/BLE signature detected nearby; position approximate", "verified": False}
        if with_counts:
            props["days_observed"] = c["days"]
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [c["lon"], c["lat"]]},
                      "properties": props})
    Path(out).write_text(json.dumps({"type": "FeatureCollection", "generated": dt.date.today().isoformat(),
                                     "source": f"Spy Spotter (SSDF {ssdf.VERSION})", "features": feats}, indent=1))
    return f"{len(feats)} public locations"


PUBLIC_PROPS = {"kind", "category", "first_seen", "last_seen", "location_accuracy_m", "method", "verified"}


def public_geojson_problems(fc):
    """Why a GeoJSON file must not go on the public map (tools/map/cameras.geojson), as a list of strings; empty
    = fine. The published file is export-public output with points deleted, nothing added: fixed infrastructure
    only, positions rounded to 4 decimals, months, no identifiers, no counts (days_observed shows a routine)."""
    import re
    bad = []
    if not isinstance(fc, dict) or fc.get("type") != "FeatureCollection" or not isinstance(fc.get("features"), list):
        return ["not a GeoJSON FeatureCollection"]
    extra = set(fc) - {"type", "generated", "source", "features"}
    if extra:
        bad.append(f"top-level keys {sorted(extra)}")
    for i, f in enumerate(fc["features"], 1):
        g, p = (f.get("geometry") or {}), (f.get("properties") or {})
        xy = g.get("coordinates") or []
        if set(f) - {"type", "geometry", "properties"}:
            bad.append(f"feature {i}: keys {sorted(set(f) - {'type', 'geometry', 'properties'})} (an id?)")
        if g.get("type") != "Point" or len(xy) != 2 or not all(isinstance(v, (int, float)) for v in xy):
            bad.append(f"feature {i}: not a 2-D point"); continue
        if any(round(v, 4) != v for v in xy) or not (-180 <= xy[0] <= 180 and -90 <= xy[1] <= 90):
            bad.append(f"feature {i}: position not rounded to 4 decimals")
        if p.get("category") not in ssdf.PUBLIC_ALLOWED:
            bad.append(f"feature {i}: category {p.get('category')!r} may not be public")
        if set(p) - PUBLIC_PROPS:
            bad.append(f"feature {i}: properties {sorted(set(p) - PUBLIC_PROPS)}")
        for k in ("first_seen", "last_seen"):
            if not re.fullmatch(r"\d{4}-\d{2}", str(p.get(k, ""))):
                bad.append(f"feature {i}: {k} is not a month (YYYY-MM)")
    return bad


# OSM tags as DeFlock maps them (deflock.me, wiki.openstreetmap.org/wiki/Tag:surveillance:type=ALPR).
OSM_TAGS = {
    "FLOCK": {"man_made": "surveillance", "surveillance": "public", "surveillance:type": "ALPR",
              "surveillance:zone": "traffic", "camera:type": "fixed", "manufacturer": "Flock Safety"},
    "ALPR": {"man_made": "surveillance", "surveillance": "public", "surveillance:type": "ALPR",
             "surveillance:zone": "traffic", "camera:type": "fixed"},
    "ACOUSTIC": {"man_made": "surveillance", "surveillance": "public", "surveillance:type": "gunshot_detector",
                 "manufacturer": "SoundThinking"},
}


def to_osm(clusters, out):
    """JOSM-ready .osm file of NEW nodes for manual review. Never upload without looking: the position is
    where the detector heard the device, not where it is mounted. OSM's automated-edits policy applies."""
    lines = ["<?xml version='1.0' encoding='UTF-8'?>", f"<osm version='0.6' generator='{APP} {APP_VERSION}'>"]
    n = 0
    for i, c in enumerate((c for c in clusters if c["category"] in OSM_TAGS), 1):
        tags = dict(OSM_TAGS[c["category"]])
        tags["fixme"] = (f"Position approximate (radio detection {c['first_seen']}..{c['last_seen']}). "
                         "Survey and move to the actual pole before uploading.")
        lines.append(f"  <node id='-{i}' action='modify' visible='true' lat='{c['lat']}' lon='{c['lon']}'>")
        for k, v in tags.items():
            lines.append(f"    <tag k={quoteattr(k)} v={quoteattr(v)} />")
        lines.append("  </node>")
        n += 1
    lines.append("</osm>")
    Path(out).write_text("\n".join(lines), encoding="utf-8")
    return f"{n} candidate nodes (review each in JOSM before any upload)"


PRIVATE_FORMATS = {"jsonl": to_jsonl, "csv": to_csv, "geojson": to_geojson, "kml": to_kml, "gpx": to_gpx,
                   "wigle": to_wigle, "rfparty": to_rfparty}
EXT = {"jsonl": ".jsonl", "csv": ".csv", "geojson": ".geojson", "kml": ".kml", "gpx": ".gpx", "wigle": ".wigle.csv",
       "rfparty": "", "osm": ".osm", "public": ".public.geojson"}
