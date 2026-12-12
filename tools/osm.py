"""
osm.py - what OpenStreetMap already knows: mapped ALPR cameras and gunshot detectors (the nodes DeFlock shows).

  fetch(bbox)            Overpass query for one bounding box -> raw JSON
  parse(data)            Overpass JSON or a GeoJSON FeatureCollection -> [{id, lat, lon, category}]
  Cache(path)            ~/.spyspotter/cache/osm/nodes.json: merged nodes + where/when they came from
  split_mapped(...)      which of our clusters are already on the map
  overlay(nodes, date)   the community map's OpenStreetMap layer (tools/map/mapped.json, spy osm-overlay)

Used by spy osm-fetch, spy export-osm --skip-mapped and spy sites --osm.

Privacy: a fetch sends the bounding box (nothing else) to the Overpass server, so pick a box wider than the
area you care about, or use --from with a file you got some other way.
License: OSM data is (c) OpenStreetMap contributors, ODbL 1.0. The cache stays on your machine and files built
from it (sites.bin) are for your own device: publishing them needs ODbL attribution. The one OSM file that IS
committed and published is tools/map/mapped.json (overlay()): a derived database, itself under ODbL 1.0, kept
apart from the project's own cameras.geojson and credited on the map page, in NOTICE and in docs/CREDITS.md.
"""
import bisect
import datetime as dt
import json
import math
import urllib.parse
import urllib.request
from pathlib import Path

from exporters import haversine_m

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "spy-spotter-osm/1.0"
LICENSE = "(c) OpenStreetMap contributors, ODbL 1.0 (https://www.openstreetmap.org/copyright)"
TYPES = {"ALPR": "ALPR", "gunshot_detector": "ACOUSTIC"}   # surveillance:type -> our category
SAME_KIND = {"FLOCK": "ALPR"}                              # an OSM ALPR node may or may not name its maker


def query(bbox=None):
    """bbox = (west, south, east, north) in degrees; None = the whole world (about 60 MB of JSON in 2026)."""
    sel = 'node["man_made"="surveillance"]["surveillance:type"~"^(ALPR|gunshot_detector)$"]'
    if bbox is None:
        return f"[out:json][timeout:240];{sel};out body;"
    w, s, e, n = bbox
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        raise ValueError("bbox must be WEST,SOUTH,EAST,NORTH in degrees, west < east and south < north")
    return f"[out:json][timeout:90];{sel}({s},{w},{n},{e});out body;"


def fetch(bbox=None, timeout=120, url=OVERPASS_URL):
    body = urllib.parse.urlencode({"data": query(bbox)}).encode()
    req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _category(tags):
    cat = TYPES.get(tags.get("surveillance:type"))
    maker = " ".join(str(tags.get(k, "")) for k in ("manufacturer", "brand", "operator", "name")).lower()
    return "FLOCK" if cat == "ALPR" and "flock" in maker else cat


def parse(data):
    """Overpass JSON ({"elements": [...]}) or GeoJSON points with OSM tags as properties."""
    out = []
    if "elements" in data:
        for el in data["elements"]:
            cat = _category(el.get("tags") or {})
            if el.get("type") == "node" and cat and "lat" in el and "lon" in el:
                out.append({"id": int(el["id"]), "lat": float(el["lat"]), "lon": float(el["lon"]), "category": cat})
    elif data.get("type") == "FeatureCollection":
        for i, f in enumerate(data.get("features") or []):
            g, props = f.get("geometry") or {}, f.get("properties") or {}
            cat = _category(props.get("tags") or props)
            if g.get("type") == "Point" and cat:
                raw = str(props.get("id") or props.get("@id") or f.get("id") or "").split("/")[-1]
                out.append({"id": int(raw) if raw.isdigit() else -(i + 1), "lat": float(g["coordinates"][1]),
                            "lon": float(g["coordinates"][0]), "category": cat})
    else:
        raise ValueError("not Overpass JSON or a GeoJSON FeatureCollection")
    return out


class Cache:
    def __init__(self, path):
        self.path = Path(path)
        d = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        self.nodes = {int(n["id"]): n for n in d.get("nodes", [])}
        self.fetches = d.get("fetches", [])

    def add(self, nodes, source, bbox=None, date=None):
        for n in nodes:
            self.nodes[int(n["id"])] = n
        self.fetches.append({"date": date or dt.date.today().isoformat(), "source": source,
                             "bbox": list(bbox) if bbox else None, "nodes": len(nodes)})
        return len(nodes)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"license": LICENSE, "fetches": self.fetches,
                                         "nodes": sorted(self.nodes.values(), key=lambda n: n["id"])}, indent=1),
                             encoding="utf-8")

    def __len__(self):
        return len(self.nodes)


def _kind(cat):
    return SAME_KIND.get(cat, cat)


def split_mapped(clusters, nodes, within=50):
    """(new, mapped): a cluster is mapped when an OSM node of the same kind is within `within` meters.
    Clusters and nodes only need lat, lon, category."""
    by_lat = sorted(nodes, key=lambda n: n["lat"])
    lats = [n["lat"] for n in by_lat]
    band = within / 111000.0 * 1.01                    # meters -> degrees of latitude, with a little slack
    new, mapped = [], []
    for c in clusters:
        lo, hi = bisect.bisect_left(lats, c["lat"] - band), bisect.bisect_right(lats, c["lat"] + band)
        hit = any(_kind(n["category"]) == _kind(c["category"]) and
                  haversine_m((c["lat"], c["lon"]), (n["lat"], n["lon"])) <= within for n in by_lat[lo:hi])
        (mapped if hit else new).append(c)
    return new, mapped


def bbox_around(lat, lon, km):
    dlat = km / 111.0
    dlon = km / (111.0 * max(0.05, math.cos(math.radians(lat))))
    return (lon - dlon, lat - dlat, lon + dlon, lat + dlat)


# --- The community map's OpenStreetMap layer -------------------------------------------------------------------
OVERLAY_SCALE = 10000                      # positions as integers of 1/10000 degree (about 11 m), like the public map
OVERLAY_CATS = ("FLOCK", "ALPR", "ACOUSTIC")
OVERLAY_KEYS = {"license", "source", "osm_base", "scale", "count", "cats"}


def overlay(nodes, osm_base=None):
    """Every mapped node as a small file for tools/map/: per category, positions sorted by latitude, latitudes as
    differences from the one before, longitudes as they are. No node ids, tags or names; nodes that round to the
    same spot become one."""
    cats = {}
    for cat in OVERLAY_CATS:
        pts = sorted({(round(n["lat"] * OVERLAY_SCALE), round(n["lon"] * OVERLAY_SCALE))
                      for n in nodes if n["category"] == cat})
        if pts:
            cats[cat] = {"lat": [p[0] - (pts[i - 1][0] if i else 0) for i, p in enumerate(pts)],
                         "lon": [p[1] for p in pts]}
    return {"license": LICENSE, "source": "OpenStreetMap, through the Overpass API (overpass-api.de)",
            "osm_base": (osm_base or dt.date.today().isoformat())[:10], "scale": OVERLAY_SCALE,
            "count": sum(len(c["lon"]) for c in cats.values()), "cats": cats}


def overlay_points(ov):
    """[(category, lat, lon)] back out of an overlay file."""
    out = []
    for cat, c in ov["cats"].items():
        lat = 0
        for d, lon in zip(c["lat"], c["lon"]):
            lat += d
            out.append((cat, lat / ov["scale"], lon / ov["scale"]))
    return out


def overlay_problems(ov):
    """Why a file must not be published as the map's OpenStreetMap layer; empty = fine."""
    if not isinstance(ov, dict) or set(ov) != OVERLAY_KEYS or not isinstance(ov["cats"], dict):
        return ["not an overlay file (keys)"]
    bad = []
    if "ODbL" not in str(ov["license"]) or "OpenStreetMap" not in str(ov["license"]):
        bad.append("the ODbL / OpenStreetMap credit is missing")
    if set(ov["cats"]) - set(OVERLAY_CATS):
        bad.append(f"categories {sorted(set(ov['cats']) - set(OVERLAY_CATS))}")
    n = 0
    for cat, c in ov["cats"].items():
        if set(c) != {"lat", "lon"} or len(c["lat"]) != len(c["lon"]):
            bad.append(f"{cat}: lat / lon lists"); continue
        if not all(type(v) is int for v in c["lat"] + c["lon"]) or any(d < 0 for d in c["lat"][1:]):
            bad.append(f"{cat}: positions must be integers sorted by latitude")
        n += len(c["lon"])
    if n != ov["count"]:
        bad.append("count does not match")
    if any(not (-90 <= la <= 90 and -180 <= lo <= 180) for _, la, lo in overlay_points(ov)) if not bad else False:
        bad.append("a position is off the globe")
    return bad
