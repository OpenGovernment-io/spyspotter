"""
sites.py - the known-sites file a detector with GPS and an SD card reads for proximity alerts (sites.bin).

Format SSK1, little-endian:
  header   4s "SSK1", uint32 count
  rows     int32 lat * 1e5, int32 lon * 1e5, uint8 category     (9 bytes each, sorted by lat then lon)
category is the index in ssdf.CATEGORIES (= bit number in the firmware's cfg::CATS masks). 1e-5 degree is
about 1 m. Sorted by latitude so the firmware can binary-search the band around its position.

Only fixed infrastructure (ssdf.PUBLIC_ALLOWED) goes in. The file can hold your own unreviewed finds, so
treat it as private; if it was built with OSM data it also carries ODbL terms (tools/osm.py).
"""
import json
import struct
from pathlib import Path

import ssdf

MAGIC = b"SSK1"
ROW = struct.Struct("<iiB")
HEAD = struct.Struct("<4sI")


def from_geojson(path):
    """cameras.geojson (spy export-public output, or any points with properties.category)."""
    out = []
    for f in json.loads(Path(path).read_text(encoding="utf-8")).get("features", []):
        g, cat = f.get("geometry") or {}, (f.get("properties") or {}).get("category")
        if g.get("type") == "Point" and cat in ssdf.PUBLIC_ALLOWED:
            out.append({"lat": float(g["coordinates"][1]), "lon": float(g["coordinates"][0]), "category": cat})
    return out


def pack(sites):
    rows = set()
    for s in sites:
        if s["category"] not in ssdf.PUBLIC_ALLOWED:
            raise ValueError(f"{s['category']} is not fixed infrastructure; sites.bin only holds "
                             f"{sorted(ssdf.PUBLIC_ALLOWED)}")
        if not (-90 <= s["lat"] <= 90 and -180 <= s["lon"] <= 180):
            raise ValueError(f"bad position {s['lat']},{s['lon']}")
        rows.add((round(s["lat"] * 1e5), round(s["lon"] * 1e5), ssdf.CATEGORIES.index(s["category"])))
    rows = sorted(rows)
    return HEAD.pack(MAGIC, len(rows)) + b"".join(ROW.pack(*r) for r in rows)


def unpack(blob):
    magic, n = HEAD.unpack_from(blob)
    if magic != MAGIC or len(blob) != HEAD.size + n * ROW.size:
        raise ValueError("not an SSK1 sites file")
    out = []
    for i in range(n):
        lat, lon, cat = ROW.unpack_from(blob, HEAD.size + i * ROW.size)
        out.append({"lat": lat / 1e5, "lon": lon / 1e5, "category": ssdf.CATEGORIES[cat]})
    return out
