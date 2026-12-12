"""
oui.py - offline MAC vendor lookup from the IEEE Registration Authority's public registries.

What it tells you: which company the IEEE assigned the first 24, 28 or 36 bits of a MAC address to. That is
usually the maker of the radio chip or module, NOT the brand on the product and never who operates it
(a camera's Wi-Fi often shows its module maker). A vendor name is a hint for a person reviewing a log;
the signatures decide categories.

What it refuses to tag:
  - locally administered addresses (second hex digit 2, 6, a or e): the device made the address up
    (phone/tablet Wi-Fi randomization, many BLE devices), so any "vendor" would be a coincidence;
  - BLE records unless target.addr_type is "public" (firmware 0.5.1+): a BLE random static address can have
    the local bit clear and still be random, so without the address type there is no way to tell;
  - 802.15.4 records (SSDF 1.3) unless target.proto is "zigbee": a Zigbee device's 64-bit address
    (target.eui64) is IEEE-assigned, from the same registries, but a Thread device makes its own up;
  - addresses in a block the IEEE subdivided (MA-L "IEEE Registration Authority") that no MA-M/MA-S
    assignment covers.

The database is built from the IEEE CSVs (MA-L oui.csv, MA-M mam.csv, MA-S oui36.csv, IAB iab.csv) into one TSV in the
user's data dir (~/.spyspotter/oui.tsv, never in git). Its header records each source URL, the download
date and the SHA-256 of each file, and every tag records the database date, so a tag can be traced back.
Lookups never touch the network; only `spy oui --update` does, and it only fetches the four IEEE files.
"""
import csv
import datetime as dt
import hashlib
import re
import urllib.request
from pathlib import Path

SOURCES = {           # registry -> (file name, URL, hex digits of the assigned prefix)
    "MA-L": ("oui.csv", "https://standards-oui.ieee.org/oui/oui.csv", 6),
    "MA-M": ("mam.csv", "https://standards-oui.ieee.org/oui28/mam.csv", 7),
    "MA-S": ("oui36.csv", "https://standards-oui.ieee.org/oui36/oui36.csv", 9),
    "IAB": ("iab.csv", "https://standards-oui.ieee.org/iab/iab.csv", 9),    # closed 2014; blocks still in use
}
USER_AGENT = "spy-spotter-oui/1.0"        # generic: the IEEE server rejects Python's default agent
SUBDIVIDED = "IEEE Registration Authority"  # MA-L blocks the IEEE split into MA-M/MA-S assignments
_MAC = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
_EUI64 = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){7}$")

# Lookup outcomes (classify()). Only VENDOR adds a tag.
VENDOR, RANDOMIZED, UNLISTED, BLE, NO_MAC = "vendor", "randomized", "unlisted", "ble-unknown", "no-mac"


# ---------------------------------------------------------------- address bits
def _first_octet(mac):
    return int(mac[:2], 16)


def is_local(mac):
    """Locally administered (U/L bit set): the address was not assigned by the IEEE."""
    return bool(_first_octet(mac) & 0x02)


def is_multicast(mac):
    return bool(_first_octet(mac) & 0x01)


# ---------------------------------------------------------------- building the database
def fetch(dest_dir, timeout=60):
    """Download the IEEE CSVs into dest_dir. Returns {registry: path}."""
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    out = {}
    for reg, (name, url, _) in SOURCES.items():
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            (dest / name).write_bytes(resp.read())
        out[reg] = dest / name
    return out


def parse_csv(path, registry):
    """Yield (prefix_hex_lower, org_name) from one IEEE registry CSV."""
    digits = SOURCES[registry][2]
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f):
            if (row.get("Registry") or "").strip() != registry:
                continue
            prefix = (row.get("Assignment") or "").strip().lower()
            name = " ".join((row.get("Organization Name") or "").split())
            if len(prefix) == digits and re.fullmatch(r"[0-9a-f]+", prefix) and name:
                yield prefix, name


def build(csv_paths, out, fetched=None):
    """Write the TSV database from {registry: csv_path}. Returns the number of entries."""
    fetched = fetched or dt.date.today().isoformat()
    lines, n = [f"# Spy Spotter OUI database, built from the IEEE Registration Authority public listings",
                f"# fetched {fetched}"], 0
    body = []
    for reg in SOURCES:
        if reg not in csv_paths:
            raise ValueError(f"missing the {reg} file ({SOURCES[reg][0]})")
        p = Path(csv_paths[reg])
        rows = sorted(dict(parse_csv(p, reg)).items())     # a re-listed prefix: the later row wins
        if not rows:
            raise ValueError(f"{p} has no {reg} rows: is it the right file?")
        lines.append(f"# source {reg} {SOURCES[reg][1]} sha256={hashlib.sha256(p.read_bytes()).hexdigest()} rows={len(rows)}")
        body += [f"{prefix}\t{reg}\t{name}" for prefix, name in rows]
        n += len(rows)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text("\n".join(lines + body) + "\n", encoding="utf-8")
    return n


def import_dir(src_dir, out, fetched=None):
    """Build from CSVs someone downloaded by hand (oui.csv, mam.csv, oui36.csv, iab.csv in one folder)."""
    src = Path(src_dir)
    return build({reg: src / name for reg, (name, _, _) in SOURCES.items()}, out, fetched)


# ---------------------------------------------------------------- lookups
class Db:
    def __init__(self, path):
        self.path = Path(path)
        self.fetched, self.sources, self.table = None, [], {6: {}, 7: {}, 9: {}}
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# fetched "):
                self.fetched = line[10:].strip()
            elif line.startswith("# source "):
                self.sources.append(line[9:])
            elif line and not line.startswith("#"):
                prefix, reg, name = line.split("\t", 2)
                self.table[len(prefix)][prefix] = (reg, name)
        if not any(self.table.values()):
            raise ValueError(f"{self.path} has no entries")

    def __len__(self):
        return sum(len(t) for t in self.table.values())

    def lookup(self, mac):
        """(registry, prefix, name) for a globally administered MAC, or None. Longest assignment wins."""
        h = mac.replace(":", "").lower()
        for digits in (9, 7, 6):
            hit = self.table[digits].get(h[:digits])
            if hit and hit[1] != SUBDIVIDED:
                return hit[0], h[:digits], hit[1]
        return None


def classify(rec, db):
    """(outcome, vendor dict or None) for one SSDF record. See the module doc for what is refused."""
    mac = str((rec.get("target") or {}).get("mac") or "").lower()
    if rec.get("sensor") == "ieee802154":          # no MAC: the 64-bit address, and only Zigbee's is assigned
        mac = str((rec.get("target") or {}).get("eui64") or "").lower()
        if not _EUI64.match(mac):
            return NO_MAC, None
        if (rec.get("target") or {}).get("proto") != "zigbee":
            return RANDOMIZED, None
    elif not _MAC.match(mac) or is_multicast(mac):
        return NO_MAC, None
    if rec.get("sensor") == "ble":
        addr_type = (rec.get("target") or {}).get("addr_type")
        if addr_type == "random":
            return RANDOMIZED, None
        if addr_type != "public":
            return BLE, None                       # older firmware: type unknown, the local bit can't tell
    if is_local(mac):
        return RANDOMIZED, None
    hit = db.lookup(mac)
    if not hit:
        return UNLISTED, None
    reg, prefix, name = hit
    return VENDOR, {"name": name, "registry": reg, "prefix": prefix, "db": db.fetched}


def tag(rec, db):
    """Copy of rec with target.vendor set (and ssdf 1.1) when the IEEE registry names one; else unchanged.
    A vendor already on the record is replaced, so re-tagging with a newer database updates it."""
    outcome, vendor = classify(rec, db)
    t = dict(rec.get("target") or {})
    t.pop("vendor", None)
    out = dict(rec)
    if vendor:
        t["vendor"] = vendor
        if str(out.get("ssdf", "1.0")) in ("1.0",):          # target.vendor is a 1.1 key; never lower a newer record
            out["ssdf"] = "1.1"
    if "target" in rec:
        out["target"] = t
    return out, outcome
