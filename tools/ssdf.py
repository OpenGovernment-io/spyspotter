"""
ssdf.py - read, normalize and validate Spy Spotter Detection Format (SSDF) records.

SSDF 1.x is one JSON object per line (JSON Lines). The schema is docs/schema/ssdf-1.6.schema.json and
the field guide is docs/DATA_FORMAT.md. Firmware 0.13.0+ writes 1.6 ("sample": true position samples of fixed
cameras, for spy pinpoint), 0.11.0-0.12.0 wrote 1.5 (category DEVICE: every other device heard),
0.10.0 wrote 1.4 (tier dongle, location.source), 0.8.0-0.9.0 wrote 1.3 (sensor ieee802154), 0.7.0 wrote 1.2 (chain, follow.moved_m, ROGUE_AP / BLE_FLOOD /
NEW_DEVICE), 0.5.1-0.6.0 wrote 1.1, older 1.0; tools add target.vendor (tools/oui.py). Firmware before 0.3.0 wrote a flat legacy record
(dev, seq, t, lat, lon, src, type, id, rssi, msg); load() upgrades those on the fly.
"""
import json
import re
from pathlib import Path

VERSION = "1.6"            # newest minor version this reader knows
SCHEMA_PATH = Path(__file__).resolve().parent.parent / "docs" / "schema" / "ssdf-1.6.schema.json"

SIGNATURE_CATEGORIES = ["FLOCK", "ALPR", "ACOUSTIC", "BODYCAM", "POLICE_GEAR", "RADIO", "CAMERA", "CRIME_CENTER",
                        "ROADSIDE", "FLEET", "GLASSES", "TRACKER", "DRONE", "SKIMMER", "HACKING_GEAR", "OTHER"]
SENSOR_CATEGORIES = ["DEAUTH", "CELL_SITE_SIMULATOR", "IR_ILLUMINATOR", "RF_STRONG", "SUBGHZ_TX",
                     "ULTRASONIC_BEACON", "ROGUE_AP", "BLE_FLOOD", "NEW_DEVICE", "STATUS", "DEVICE"]
CATEGORIES = SIGNATURE_CATEGORIES + SENSOR_CATEGORIES
SENSORS = ["wifi", "ble", "ieee802154", "rayhunter", "ir", "rf", "subghz", "ultrasonic", "system"]

# Fixed infrastructure: the only categories that may ever appear in a public export.
PUBLIC_ALLOWED = {"FLOCK", "ALPR", "ACOUSTIC", "CRIME_CENTER", "ROADSIDE"}
PUBLIC_DEFAULT = {"FLOCK", "ALPR"}

# Plain-language names for people reading exports.
CATEGORY_TEXT = {
    "FLOCK": "Flock device", "ALPR": "License plate reader", "ACOUSTIC": "Acoustic gunshot sensor",
    "BODYCAM": "Body camera", "POLICE_GEAR": "Police equipment", "RADIO": "Two-way radio",
    "CAMERA": "Camera", "CRIME_CENTER": "Real-time crime center hub", "ROADSIDE": "Roadside tracking sensor",
    "FLEET": "Fleet telematics", "GLASSES": "Camera glasses", "TRACKER": "Item tracker following you",
    "DRONE": "Drone", "SKIMMER": "Card skimmer", "HACKING_GEAR": "Hacking tool", "OTHER": "Other",
    "DEAUTH": "Wi-Fi deauthentication attack", "CELL_SITE_SIMULATOR": "Cell-site simulator warning (Rayhunter)",
    "IR_ILLUMINATOR": "Infrared illuminator", "RF_STRONG": "Strong RF source", "SUBGHZ_TX": "Sub-GHz transmitter",
    "ULTRASONIC_BEACON": "Near-ultrasonic beacon", "ROGUE_AP": "Suspicious Wi-Fi access point",
    "BLE_FLOOD": "Bluetooth advertising flood", "NEW_DEVICE": "New device since the baseline",
    "STATUS": "Device status", "DEVICE": "Other nearby device",
}

_LEGACY_TYPE = {"RH": "CELL_SITE_SIMULATOR", "STINGRAY": "CELL_SITE_SIMULATOR", "IR": "IR_ILLUMINATOR",
                "US": "ULTRASONIC_BEACON", "RF": "RF_STRONG", "SUB": "SUBGHZ_TX", "BOOT": "STATUS"}
_LEGACY_SRC = {"bt": "ble", "rh": "rayhunter", "us": "ultrasonic", "sys": "system"}


class Invalid(ValueError):
    pass


def from_legacy(r):
    """Upgrade a pre-0.3.0 flat record to SSDF."""
    cat = str(r.get("type") or "OTHER").upper()
    cat = _LEGACY_TYPE.get(cat, cat if cat in CATEGORIES else "OTHER")
    src = str(r.get("src") or "system").lower()
    src = _LEGACY_SRC.get(src, src if src in SENSORS else "system")
    out = {"ssdf": VERSION, "device": {"id": r.get("dev") or "unknown", "firmware": "<0.3.0"},
           "seq": max(1, int(r.get("seq") or 1)), "time": r.get("t") or None,
           "location": ({"lat": r["lat"], "lon": r["lon"]} if r.get("lat") is not None and r.get("lon") is not None
                        else None),
           "sensor": src, "category": cat}
    if r.get("msg"):
        out["label"] = r["msg"]
    if r.get("rssi") is not None:
        out["signal"] = {"rssi_dbm": r["rssi"]}
    ident = r.get("id") or ""
    if ident.startswith("sig"):
        out["signature"] = {"id": ident}
    elif ident.count(":") == 5:
        out["target"] = {"mac": ident.lower()}
    out["legacy"] = True
    return out


def normalize(r):
    """Return an SSDF 1.x dict for any record we know how to read."""
    if not isinstance(r, dict):
        raise Invalid("record is not a JSON object")
    if "ssdf" in r:
        if str(r["ssdf"]).split(".")[0] != "1":
            raise Invalid(f"unsupported SSDF version {r['ssdf']}")
        return r
    if "dev" in r and "seq" in r:
        return from_legacy(r)
    raise Invalid("not an SSDF or legacy Spy Spotter record")


def iter_lines(paths):
    """Yield (source, line_no, dict) from .jsonl files, '-' for stdin. Skips '#' console lines."""
    import sys
    for p in paths:
        fh = sys.stdin if p == "-" else open(p, encoding="utf-8", errors="replace")
        with fh:
            for n, line in enumerate(fh, 1):
                line = line.strip()
                if not line or line[0] != "{":
                    continue
                try:
                    yield p, n, json.loads(line)
                except json.JSONDecodeError as e:
                    yield p, n, Invalid(f"bad JSON: {e.msg}")


def load(paths, strict=False):
    """All records from the given files, normalized. Bad lines are skipped (or raise with strict)."""
    out = []
    for src, n, obj in iter_lines(paths):
        try:
            if isinstance(obj, Exception):
                raise obj
            out.append(normalize(obj))
        except Invalid as e:
            if strict:
                raise Invalid(f"{src}:{n}: {e}")
    return out


# ---------------------------------------------------------------- validation
_validator = None


def _schema_validator():
    global _validator
    if _validator is None:
        try:
            import jsonschema
            schema = json.loads(SCHEMA_PATH.read_text())
            cls = getattr(jsonschema, "Draft202012Validator", None)   # jsonschema >= 4.0
            _validator = cls(schema) if cls else False                # older: fall back to basic checks
        except ImportError:
            _validator = False
    return _validator


def validate(rec):
    """List of problems with one record (empty = valid). Uses jsonschema if installed."""
    v = _schema_validator()
    if v:
        return [f"{'/'.join(map(str, e.path)) or '(root)'}: {e.message}" for e in v.iter_errors(rec)]
    errs = []                                     # minimal fallback when jsonschema isn't installed
    for k in ("ssdf", "device", "seq", "sensor", "category"):
        if k not in rec:
            errs.append(f"missing {k}")
    if rec.get("category") not in CATEGORIES:
        errs.append(f"category: unknown {rec.get('category')!r}")
    if rec.get("sensor") not in SENSORS:
        errs.append(f"sensor: unknown {rec.get('sensor')!r}")
    m = (rec.get("target") or {}).get("mac")
    if m is not None and not re.fullmatch(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}", str(m)):
        errs.append("target/mac: not lowercase aa:bb:cc:dd:ee:ff")
    loc = rec.get("location")
    if loc is not None and not (-90 <= loc.get("lat", 99) <= 90 and -180 <= loc.get("lon", 999) <= 180):
        errs.append("location: lat/lon out of range")
    return errs


# ---------------------------------------------------------------- convenience accessors
def latlon(r):
    loc = r.get("location") or {}
    if loc.get("lat") is None or loc.get("lon") is None:
        return None
    return float(loc["lat"]), float(loc["lon"])


def rssi(r):
    return (r.get("signal") or {}).get("rssi_dbm")


def mac(r):
    return (r.get("target") or {}).get("mac")


def title(r):
    return r.get("label") or CATEGORY_TEXT.get(r.get("category"), r.get("category"))


def key(r):
    return (r["device"]["id"], int(r["seq"]))


def is_sample(r):
    """SSDF 1.6: a position sample of a fixed camera between its alerts (firmware lib/common/sample.h).
    A measurement for spy pinpoint, not another sighting: not counted, mapped, reported or uploaded."""
    return r.get("sample") is True


def is_detection(r):
    return r.get("category") != "STATUS" and not is_sample(r)
