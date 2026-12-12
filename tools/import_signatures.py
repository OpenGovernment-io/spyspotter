#!/usr/bin/env python3
"""
import_signatures.py - build firmware/signatures/signatures.json from upstream projects.

Every entry records which project(s) it came from, the file, the pinned commit and the
license. Nothing is hand-invented: entries either come straight out of upstream tables
or (for a few detectors upstream expresses in code, not tables) cite the exact file/line.

Usage:
  python tools/import_signatures.py --upstream ../upstream      # dirs cloned as owner_repo
  python tools/import_signatures.py --upstream ../upstream --check   # verify pinned commits only

Clone the sources first (pinned commits are in SOURCES below):
  git clone https://github.com/B0z0dcl0wn/SignalSweep        upstream/B0z0dcl0wn_SignalSweep
  git clone https://github.com/simeononsecurity/eye-spy      upstream/simeononsecurity_eye-spy
  git clone https://github.com/ReconGrunt/FlipDeFlock         upstream/ReconGrunt_FlipDeFlock
  git clone https://github.com/colonelpanichacks/flock-you   upstream/colonelpanichacks_flock-you
"""
import argparse, json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "firmware" / "signatures" / "signatures.json"

SOURCES = {
    "signalsweep": {"repo": "B0z0dcl0wn/SignalSweep", "dir": "B0z0dcl0wn_SignalSweep",
                    "commit": "3af18d99c4f2", "license": "GPL-3.0-or-later"},
    "eyespy":      {"repo": "simeononsecurity/eye-spy", "dir": "simeononsecurity_eye-spy",
                    "commit": "5dba436175fd", "license": "Apache-2.0 (NOTICE: attribute SimeonOnSecurity)"},
    "flipdeflock": {"repo": "ReconGrunt/FlipDeFlock", "dir": "ReconGrunt_FlipDeFlock",
                    "commit": "343f87e5dc38", "license": "GPL-3.0-or-later (name/logo not licensed)"},
    "flockyou":    {"repo": "colonelpanichacks/flock-you", "dir": "colonelpanichacks_flock-you",
                    "commit": "1e814bc07ec9", "license": "MIT"},
}

# Normalized categories (also used by firmware and the public export filter)
CATS = ["FLOCK", "ALPR", "ACOUSTIC", "BODYCAM", "POLICE_GEAR", "RADIO", "CAMERA", "CRIME_CENTER",
        "ROADSIDE", "FLEET", "GLASSES", "TRACKER", "DRONE", "SKIMMER", "HACKING_GEAR", "OTHER"]


def categorize(label, cat):
    s = f"{label} {cat}".lower()
    rules = [("flock", "FLOCK"), ("raven", "FLOCK"), ("penguin", "FLOCK"), ("pigvision", "FLOCK"),
             ("soundthinking", "ACOUSTIC"), ("shotspotter", "ACOUSTIC"),
             ("glasses", "GLASSES"), ("spectacles", "GLASSES"), ("meta device", "GLASSES"),
             ("tracker", "TRACKER"), ("airtag", "TRACKER"), ("smarttag", "TRACKER"), ("tile", "TRACKER"),
             ("chipolo", "TRACKER"), ("dult", "TRACKER"), ("find my", "TRACKER"), ("fmdn", "TRACKER"),
             ("body cam", "BODYCAM"), ("bodyworn", "BODYCAM"), ("axon", "BODYCAM"), ("wolfcom", "BODYCAM"),
             ("vievu", "BODYCAM"), ("watchguard", "BODYCAM"), ("digital ally", "BODYCAM"), ("zepcam", "BODYCAM"),
             ("pro-vision", "BODYCAM"), ("mobile-vision", "BODYCAM"), ("reveal media", "BODYCAM"),
             ("digital barriers", "BODYCAM"),
             ("alpr", "ALPR"), ("plate", "ALPR"), ("lpr", "ALPR"), ("vigilant", "ALPR"), ("genetec", "ALPR"),
             ("traffic enforcement", "ALPR"), ("tolling", "ALPR"), ("ubicquia", "ALPR"),
             ("radar", "POLICE_GEAR"), ("lightbar", "POLICE_GEAR"), ("vehicle dock", "POLICE_GEAR"),
             ("police", "POLICE_GEAR"), ("motorola solutions", "POLICE_GEAR"),
             ("radio", "RADIO"), ("fusus", "CRIME_CENTER"),
             ("roadside", "ROADSIDE"), ("bliptrack", "ROADSIDE"), ("bluetoad", "ROADSIDE"),
             ("fleet", "FLEET"), ("cradlepoint", "FLEET"), ("sierra", "FLEET"), ("peplink", "FLEET"),
             ("drone", "DRONE"), ("remote id", "DRONE"),
             ("skimmer", "SKIMMER"), ("hc-0", "SKIMMER"),
             ("hacking", "HACKING_GEAR"), ("flipper", "HACKING_GEAR"), ("pineapple", "HACKING_GEAR"),
             ("bruce", "HACKING_GEAR"), ("marauder", "HACKING_GEAR"), ("ghostesp", "HACKING_GEAR"),
             ("oui-spy", "HACKING_GEAR"), ("deauther", "HACKING_GEAR"), ("porkchop", "HACKING_GEAR"),
             ("evil", "HACKING_GEAR"), ("rick roll", "HACKING_GEAR"),
             ("camera", "CAMERA"), ("verkada", "CAMERA"), ("avigilon", "CAMERA"), ("axis", "CAMERA"),
             ("jenoptik", "ALPR"), ("kapsch", "ALPR"), ("elsag", "ALPR"), ("selex", "ALPR")]
    for k, c in rules:
        if k in s:
            return c
    return "OTHER"


def tier(weight):
    # Semantics follow SignalSweep's comments: >=70 may alert on its own, 60 is "listed"
    # (reported, never alerts alone), lower is weak supporting evidence.
    if weight is None:
        return "weak"
    return "alert" if weight >= 70 else ("listed" if weight >= 60 else "weak")


def norm_prefix(p):
    return p.lower().replace("-", ":").strip()


SKIPPED = []


class DB:
    def __init__(self):
        self.entries = {}

    def add(self, src_key, file, line, label, category, mtype, value, weight=None, extra=None, note=None):
        key = (mtype, json.dumps(value, sort_keys=True), json.dumps(extra, sort_keys=True))
        src = dict(project=SOURCES[src_key]["repo"], file=file, line=line,
                   commit=SOURCES[src_key]["commit"], license=SOURCES[src_key]["license"])
        if key in self.entries:
            e = self.entries[key]
            if not any(s["project"] == src["project"] for s in e["sources"]):
                e["sources"].append(src)
            if weight is not None and (e["weight"] is None or weight > e["weight"]):
                e["weight"] = weight
                e["tier"] = tier(weight)
            return
        e = {"label": label, "category": category, "match": {"type": mtype, "value": value},
             "weight": weight, "tier": tier(weight), "sources": [src]}
        if extra:
            e["match"]["and"] = extra
        if note:
            e["note"] = note
        self.entries[key] = e


def strip_comments(code):
    code = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), code, flags=re.S)
    return re.sub(r"//[^\n]*", "", code)


def line_of(text, idx):
    return text.count("\n", 0, idx) + 1


# ---------------------------------------------------------------- SignalSweep
def import_signalsweep(db, up):
    rel = "firmware/src/mode_watchers_watch.cpp"
    raw = (up / SOURCES["signalsweep"]["dir"] / rel).read_text()
    code = strip_comments(raw)
    start = code.index("auto addRule")
    end = code.index("serializeJsonPretty", start)
    block = code[start:end].replace("HACKING_GEAR_CATEGORY", '"Hacking gear"')
    base = code[:start].count("\n")
    arrays = {m.group(1): re.findall(r'"([^"]*)"', m.group(2))
              for m in re.finditer(r'const char\*\s*(\w+)\[\]\s*=\s*\{(.*?)\};', block, re.S)}

    def emit(args, ln):
        args = [a.strip() for a in args]
        if len(args) < 6:
            return False
        lits = []
        for a in args[:6]:
            m = re.fullmatch(r'"([^"]*)"', a)
            if not m:
                return False
            lits.append(m.group(1))
        name, cat, oui, mfg, dev, uuid = lits
        weight = int(args[6]) if len(args) > 6 and re.fullmatch(r"\d+", args[6]) else None
        weight = weight or None
        ssid = re.fullmatch(r'"([^"]*)"', args[7]).group(1) if len(args) > 7 else ""
        c = categorize(name, cat)
        conds = []
        if oui:  conds.append(("mac_prefix", norm_prefix(oui)))
        if mfg:  conds.append(("ble_mfr_id", int(mfg, 16)))
        if dev:  conds.append(("ble_name_contains", dev.lower()))
        if uuid: conds.append(("ble_uuid", uuid.lower()))
        if ssid: conds.append(("ssid_prefix", ssid))
        if not conds:
            return False
        first, rest = conds[0], conds[1:]
        extra = [{"type": t, "value": v} for t, v in rest] or None
        db.add("signalsweep", rel, base + ln, name, c, first[0], first[1], weight, extra)
        return True

    def split_args(s):
        out, depth, cur, q = [], 0, "", False
        for ch in s:
            if ch == '"':
                q = not q
            if not q and ch in "({":
                depth += 1
            if not q and ch in ")}":
                depth -= 1
            if not q and depth == 0 and ch == ",":
                out.append(cur); cur = ""
            else:
                cur += ch
        out.append(cur)
        return out

    done = skipped = 0
    # for-loops: for (const char* v : {..}) addRule(..v..);  and  for (const char* v : arrname) addRule(..)
    loop_re = re.compile(r'for\s*\(\s*const char\*\s*(\w+)\s*:\s*(\{[^}]*\}|\w+)\s*\)\s*\{?\s*addRule\((.*?)\);', re.S)
    consumed = []
    for m in loop_re.finditer(block):
        var, src, argstr = m.group(1), m.group(2), m.group(3)
        vals = re.findall(r'"([^"]*)"', src) if src.startswith("{") else arrays.get(src, [])
        for v in vals:
            args = [f'"{v}"' if a.strip() == var else a for a in split_args(argstr)]
            if emit(args, line_of(block, m.start())):
                done += 1
            else:
                skipped += 1
        consumed.append((m.start(), m.end()))
    for m in re.finditer(r'addRule\((.*?)\);', block, re.S):
        if m.start() == block.find("addRule = ") or any(a <= m.start() < b for a, b in consumed):
            continue
        if emit(split_args(m.group(1)), line_of(block, m.start())):
            done += 1
        else:
            skipped += 1
            if "addRule = " not in block[m.start()-12:m.start()+12]:
                SKIPPED.append(" ".join(m.group(1).split())[:110])
    return done, skipped


# ---------------------------------------------------------------- Eye Spy
def c_bytes(body):
    return [":".join(f"{int(x, 16):02x}" for x in re.findall(r"0x([0-9a-fA-F]{2})", grp))
            for grp in re.findall(r"\{([^{}]*)\}", body)]


def import_eyespy(db, up):
    rel = "src/es_detect.h"
    raw = (up / SOURCES["eyespy"]["dir"] / rel).read_text()
    code = strip_comments(raw)
    n = 0
    tables = {  # table -> (label, category, weight, match type)
        "CAM_OUIS": ("Camera vendor (Eye Spy table)", "CAMERA", 40, "mac_prefix"),
        "FLOCK_OUIS": ("Flock OUI", "FLOCK", 70, "mac_prefix"),
        "FLOCK_MFR_OUIS": ("Flock contract-manufacturer OUI", "FLOCK", 30, "mac_prefix"),
        "FLOCK_FW_DEFAULT_MACS": ("Flock camera factory-default MAC", "FLOCK", 90, "exact_mac"),
        "SOUNDTHINKING_OUIS": ("SoundThinking / ShotSpotter", "ACOUSTIC", 70, "mac_prefix"),
        "ALPR_OUIS": ("Motorola Solutions / Vigilant", "ALPR", 60, "mac_prefix"),
    }
    for name, (label, cat, w, mt) in tables.items():
        m = re.search(name + r"\[\]\[\d\]\s*=\s*\{(.*?)\};", raw, re.S)
        for row in m.group(1).splitlines():
            vendor = re.search(r"//\s*([^(\n]+)", row)
            lbl = f"{vendor.group(1).strip()} camera" if (name == "CAM_OUIS" and vendor) else label
            for v in c_bytes(re.sub(r"//.*", "", row)):
                db.add("eyespy", rel, line_of(raw, m.start()), lbl, cat, mt, v, w); n += 1
    kw = {"FLOCK_SSID_KW": ("Flock SSID keyword", "FLOCK", 70), "ALPR_SSID_KW": ("ALPR SSID keyword", "ALPR", 50),
          "CAM_SSID_KW": ("Camera SSID keyword", "CAMERA", 20)}
    for name, (label, cat, w) in kw.items():
        m = re.search(name + r"\[\]\s*=\s*\{(.*?)\};", code, re.S)
        for v in re.findall(r'"([^"]*)"', m.group(1)):
            db.add("eyespy", rel, line_of(code, m.start()), label, cat, "ssid_contains", v, w); n += 1
    m = re.search(r"FLOCK_BLE_NAMES\[\]\s*=\s*\{(.*?)\};", code, re.S)
    for v in re.findall(r'"([^"]*)"', m.group(1)):
        db.add("eyespy", rel, line_of(code, m.start()), "Flock BLE name", "FLOCK", "ble_name_contains", v, 60); n += 1
    m = re.search(r"FLOCK_BLE_MFR_IDS\[\]\s*=\s*\{(.*?)\};", code, re.S)
    for v in re.findall(r"0x([0-9A-Fa-f]{4})", m.group(1)):
        db.add("eyespy", rel, line_of(code, m.start()), "Flock BLE manufacturer ID (XUNTONG)", "FLOCK",
               "ble_mfr_id", int(v, 16), 60); n += 1
    m = re.search(r"RAVEN_UUIDS\[\]\s*=\s*\{(.*?)\};", code, re.S)
    for v in re.findall(r'"([^"]*)"', m.group(1)):
        db.add("eyespy", rel, line_of(code, m.start()), "Flock Raven service UUID", "FLOCK", "ble_uuid",
               v[4:8].lower() if v.endswith("-0000-1000-8000-00805f9b34fb") else v.lower(), 60); n += 1
    lo = int(re.search(r"RAVEN_SVC_MIN\s+0x([0-9A-Fa-f]+)", code).group(1), 16)
    hi = int(re.search(r"RAVEN_SVC_MAX\s+0x([0-9A-Fa-f]+)", code).group(1), 16)
    db.add("eyespy", rel, line_of(code, code.index("RAVEN_SVC_MIN")), "Flock Raven service range", "FLOCK",
           "ble_uuid16_range", [lo, hi], 60,
           note="Exclude standard Bluetooth SIG services (see standard_services in rules)"); n += 1
    for u in re.findall(r'#define\s+(?:FLOCK_ACCESSORY_UUID|NORDIC_DFU_UUID)\s+"([^"]+)"', code):
        lbl = "Flock accessory (Penguin battery) service" if u.startswith("e8cc") else "Nordic DFU service (Flock battery while updating)"
        db.add("eyespy", rel, line_of(code, code.index(u)), lbl, "FLOCK", "ble_uuid", u.lower(),
               80 if u.startswith("e8cc") else 30); n += 1
    m = re.search(r"SKIMMER_NAMES\[\]\s*=\s*\{(.*?)\};", code, re.S)
    for v in re.findall(r'"([^"]*)"', m.group(1)):
        db.add("eyespy", rel, line_of(code, m.start()), "Card-skimmer Bluetooth module (HC-0x)", "SKIMMER",
               "ble_name_exact", v, 60); n += 1
    # Detectors Eye Spy expresses in code (src/main.cpp header table + branches)
    main = "src/main.cpp"
    db.add("eyespy", main, 459, "Axon Enterprise device", "BODYCAM", "mac_prefix", "00:25:df", 70); n += 1
    db.add("eyespy", main, 611, "Drone Remote ID (OpenDroneID, BLE)", "DRONE", "ble_uuid", "fffa", 70); n += 1
    db.add("eyespy", main, 630, "Samsung SmartTag", "TRACKER", "ble_uuid", "fd5a", None,
           note="Follow-gated: alert only on sustained presence"); n += 1
    db.add("eyespy", main, 635, "Tile tracker", "TRACKER", "ble_uuid", "feed", None,
           note="Follow-gated. SignalSweep notes Skullcandy headsets also list FEED"); n += 1
    db.add("eyespy", main, 635, "Tile tracker", "TRACKER", "ble_uuid", "feec", None, note="Follow-gated"); n += 1
    return n


# ---------------------------------------------------------------- FlipDeFlock
def import_flipdeflock(db, up):
    rel = "helpers/flock_db.c"
    code = strip_comments((up / SOURCES["flipdeflock"]["dir"] / rel).read_text())
    tables = {"flock_ouis": ("Flock OUI", "FLOCK", None), "soundthinking_ouis": ("SoundThinking", "ACOUSTIC", 70),
              "axon_ouis": ("Axon Enterprise device", "BODYCAM", 70), "ubicquia_ouis": ("Ubicquia streetlight node (Axon Lightpost ALPR platform)", "ALPR", 60),
              "motorola_ouis": ("Motorola Solutions device", "POLICE_GEAR", 60), "verkada_ouis": ("Verkada camera", "CAMERA", 60),
              "genetec_ouis": ("Genetec (AutoVu ALPR)", "ALPR", 60), "avigilon_ouis": ("Avigilon Alta device", "CAMERA", 60),
              "utility_ouis": ("Utility Inc. (BodyWorn) camera", "BODYCAM", 70), "digitalally_ouis": ("Digital Ally camera", "BODYCAM", 70),
              "drone_ouis": ("Drone manufacturer", "DRONE", 60)}
    n = 0
    for name, (label, cat, w) in tables.items():
        m = re.search(name + r"\[\]\[3\]\s*=\s*\{(.*?)\};", code, re.S)
        if not m:
            continue
        for v in c_bytes(m.group(1)):
            db.add("flipdeflock", rel, line_of(code, m.start()), label, cat, "mac_prefix", v, w); n += 1
    return n


# ---------------------------------------------------------------- Flock-You (original)
def import_flockyou(db, up):
    rel = "main.cpp"
    code = strip_comments((up / SOURCES["flockyou"]["dir"] / rel).read_text())
    n = 0
    m = re.search(r"target_ouis\[\]\s*=\s*\{(.*?)\};", code, re.S)
    if m:
        for v in re.findall(r'"([0-9a-fA-F:]{8})"', m.group(1)):
            db.add("flockyou", rel, line_of(code, m.start()), "Flock OUI", "FLOCK", "mac_prefix", v.lower(), None); n += 1
    m = re.search(r"target_ssid_keywords\[\]\s*=\s*\{(.*?)\};", code, re.S)
    if m:
        for v in re.findall(r'"([^"]*)"', m.group(1)):
            db.add("flockyou", rel, line_of(code, m.start()), "Flock SSID keyword", "FLOCK", "ssid_contains", v, 70); n += 1
    return n


# ---------------------------------------------------------------- code-expressed tracker detectors
def add_coded_trackers(db):
    rel = "firmware/src/mode_watchers_watch.cpp"
    db.add("signalsweep", rel, 1193, "Apple Find My / AirTag (separated from owner)", "TRACKER", "ble_mfr_data",
           {"company": 0x004C, "offset": 2, "byte": 0x12}, None,
           note="Not a bare 0x004C match (that is every Apple device). Follow-gated.")
    db.add("signalsweep", rel, 1308, "Google Find Hub (FMDN) tracker", "TRACKER", "ble_service_data",
           {"uuid16": 0xFEAA, "offset": 0, "bytes": [0x40, 0x41]}, None,
           note="0x41 = unwanted-tracking mode. Eddystone shares 0xFEAA: check frame byte. Follow-gated.")
    db.add("eyespy", "src/main.cpp", 511, "Apple Find My accessory", "TRACKER", "ble_mfr_data",
           {"company": 0x004C, "offset": 2, "byte": 0x1E}, None, note="Follow-gated")


# ---------------------------------------------------------------- our corrections to upstream (2026-11-20)
# Daniel's Dongle reported Flock cameras that weren't. Checked every Flock prefix against the IEEE registry
# (tools/oui.py, MA-L list fetched 2026-11-14): only b4:1e:52 is assigned to Flock Safety. The rest belong to
# module makers (Liteon, Silicon Labs, USI: what Flock's hardware is built from, so kept as upstream weighs
# them; the viewer's review step asks about finds that rest on one of them alone) or to makers of everyday
# consumer products, which alone alerted on smart plugs, phones and TVs. Those go down to weak: they now
# count only next to other Flock evidence (an SSID keyword, say: 30 + 70 = 100 still alerts).
CONSUMER_OUIS = {"3c:61:05": "Espressif", "3c:71:bf": "Espressif", "a4:cf:12": "Espressif",
                 "48:27:ea": "Samsung Electronics", "d4:bb:e6": "Huawei Device"}
CONSUMER_W = 30
# Keywords that are ordinary words or letter groups inside other names ("Ravens", "Craven", "PenguinHouse"):
# matched only as a whole word (letters and digits on neither side) instead of anywhere in the SSID.
WORD_ONLY = {"raven", "penguin", "fs ext", "fs ext battery", "flck"}


def adjust(db):
    """Apply the corrections above to the imported entries. Returns a list of what changed."""
    log = []
    for key, e in list(db.entries.items()):
        m = e["match"]
        if m["type"] == "mac_prefix" and int(m["value"][:2], 16) & 0x02:
            # Locally administered bit set: a made-up address range (phones' private Wi-Fi addresses), never
            # a vendor's block, so any device can land in it by chance.
            del db.entries[key]
            log.append(f"dropped {m['value']} ({e['label']}): locally administered, not a vendor prefix")
        elif e["category"] == "FLOCK" and m["type"] == "mac_prefix" and m["value"] in CONSUMER_OUIS:
            v = CONSUMER_OUIS[m["value"]]
            e["weight"], e["tier"] = CONSUMER_W, tier(CONSUMER_W)
            e["note"] = (f"IEEE assigns this prefix to {v}, used in many consumer products: weak (ours, 2026-11-20; "
                         "upstream weight 70)")
            log.append(f"weak {m['value']} ({v})")
        elif e["category"] == "FLOCK" and m["type"] == "ssid_contains" and m["value"] in WORD_ONLY:
            m["type"] = "ssid_word"
            e["note"] = "Matched as a whole word, not anywhere in the SSID (ours, 2026-11-20; upstream: contains)"
            log.append(f"whole word {m['value']!r}")
    return log


RULES = {
    "tracker_follow": {"min_hits": 3, "min_duration_s": 1800, "max_gap_s": 300,
                       "source": "simeononsecurity/eye-spy src/es_detect.h (TRACKER_FOLLOW_*)",
                       # ours, not Eye Spy's: with GPS the tag must also have moved this far with you
                       # (the location-change idea is AirGuard's). Untested in the field.
                       "min_move_m": 300},
    "unknown_follower": {"min_hits": 3, "min_duration_s": 300,
                         "source": "simeononsecurity/eye-spy (follower engine, per project write-up)"},
    "min_rssi_dbm": -90,
    "standard_services_never_vendor_evidence": [0x1800, 0x1801, 0x1804, 0x1805, 0x1808, 0x1809, 0x180A, 0x180D,
        0x180F, 0x1810, 0x1811, 0x1812, 0x1813, 0x1814, 0x1815, 0x1816, 0x1818, 0x1819, 0x181A, 0x181C, 0x181D,
        0x181E, 0x181F, 0x1820, 0x1821, 0x1822, 0x1823, 0x1826, 0x183A],
    "default_off_categories": ["HACKING_GEAR", "FLEET"],
    "never_public_categories": ["TRACKER", "GLASSES", "HACKING_GEAR", "SKIMMER", "OTHER"],
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--upstream", required=True, type=Path)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    for k, s in SOURCES.items():
        d = a.upstream / s["dir"]
        if not d.exists():
            sys.exit(f"missing {d} (clone {s['repo']})")
        head = subprocess.run(["git", "-C", str(d), "rev-parse", "--short=12", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
        if head != s["commit"]:
            print(f"! {s['repo']} is at {head}, pinned {s['commit']}: review the diff, then update SOURCES")
    if a.check:
        return
    db = DB()
    ss_ok, ss_skip = import_signalsweep(db, a.upstream)
    es = import_eyespy(db, a.upstream)
    fd = import_flipdeflock(db, a.upstream)
    fy = import_flockyou(db, a.upstream)
    add_coded_trackers(db)
    changed = adjust(db)
    entries = sorted(db.entries.values(), key=lambda e: (e["category"], e["label"], str(e["match"]["value"])))
    for i, e in enumerate(entries):
        e["id"] = f"sig{i:04d}"
    out = {"schema": 1, "generated_by": "tools/import_signatures.py",
           "sources": SOURCES, "rules": RULES, "categories": CATS, "signatures": entries}
    OUT.write_text(json.dumps(out, indent=1))
    by = {}
    for e in entries:
        by[e["category"]] = by.get(e["category"], 0) + 1
    print(f"SignalSweep rules: {ss_ok} imported, {ss_skip} skipped | Eye Spy: {es} | FlipDeFlock: {fd} | Flock-You: {fy}")
    for x in SKIPPED:
        print("  skipped (non-literal):", x)
    for x in changed:
        print("  corrected:", x)
    print(f"{len(entries)} unique signatures -> {OUT.relative_to(ROOT)}")
    print("by category:", dict(sorted(by.items(), key=lambda x: -x[1])))


if __name__ == "__main__":
    main()
