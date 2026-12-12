#!/usr/bin/env python3
"""
spy.py - one tool for Spy Spotter data.

  Getting data in
    dump            read a Mini's or Dongle's flash log over USB    spy dump --port COM5 -o mini.jsonl
    import          add .jsonl files (SD card copy, dump) to the DB spy import E:\\log.jsonl
    pull            fetch encrypted batches from the VPS            spy pull
    keygen          make the key pair for encrypted uploads         spy keygen
    pull --contrib  fetch contributors' signed batches              spy pull --contrib

  Contributing (anonymous account, no sign-up: docs/CONTRIBUTE.md)
    account         make / show / restore your anonymous account    spy account --new --name "Elm St watch"
    upload          send fixed-camera detections to the project     spy upload E:\\log.jsonl
    leaderboard     contributor ranking from the reviewed map       spy leaderboard --sites cameras.geojson

  Checking and converting
    validate        check files against the SSDF schema             spy validate log.jsonl
    verify          was the log changed after the device wrote it?  spy verify E:\\log.jsonl
    open            decrypt a sealed log (seal_log) with your key   spy open E:\\log.jsonl -o plain.jsonl
    convert         file -> another format, no DB needed            spy convert log.jsonl --to kml
    vendors         who registered each MAC block (offline IEEE)    spy vendors log.jsonl [-o tagged.jsonl]
    oui             get / check the IEEE vendor database            spy oui --update | spy oui b4:1e:52:00:00:01
    export          everything in the DB -> all private formats     spy export --out export/
    export-public   fixed cameras only, safe to publish             spy export-public --exclude 41.3,-72.9,500
    export-osm      candidate DeFlock/OSM nodes for JOSM review     spy export-osm [--skip-mapped]
    osm-fetch       cache what OpenStreetMap already has mapped     spy osm-fetch --bbox -73.1,41.2,-72.7,41.5
    osm-overlay     the community map's OpenStreetMap layer         spy osm-overlay [--from overpass.json]
    sites           known-camera file for the SD card (sites.bin)   spy sites --from cameras.geojson --osm
    pinpoint        where each camera is, from signal vs. position  spy pinpoint log.jsonl [-o spots.geojson]

  Reporting (private unless --redact)
    report          one-page summary of a trip or sweep             spy report log.jsonl [--redact] [--pdf r.pdf]
    request         draft a public-records request for a site       spy request log.jsonl --site 1 --agency "..."

  Signature updates (no reflashing; firmware 0.9.0+)
    sigs            what a device uses / send it a signatures.bin   spy sigs --port COM5 [--send signatures.bin]
    sigs --build    maintainers: sign the signature tables          spy sigs --build signatures.bin
    sigkey          maintainers: the signing key                    spy sigkey --new | --pin

  Setting up
    setup           name, volume, Rayhunter Wi-Fi... over USB      spy setup --port COM5
                    (or the setup page: https://opengovernment.io/surveillance/setup/)

  Live
    live            watch the device over USB and forward alerts   spy live --port COM5 --ntfy https://ntfy.sh/xyz

Formats for convert/export: jsonl csv geojson kml gpx wigle rfparty (docs/INTEGRATIONS.md).
Requires: pip install -r tools/requirements.txt  (only what a command needs is imported)
Data lives in ~/.spyspotter (override with SPY_HOME). If only an older folder exists (~/.snoopspotter from the
Snoop Spotter name, or ~/.detector), that one is used as it is: nothing is moved.
"""
import argparse, base64, json, os, sqlite3, sys, time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote, urljoin

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ssdf, exporters, contrib, oui  # noqa: E402

def _home():
    """SPY_HOME, else ~/.spyspotter; an older name (env var or folder) is used only when the new one isn't there."""
    for var in ("SPY_HOME", "SNOOP_HOME", "DETECTOR_HOME"):
        if os.environ.get(var):
            return Path(os.environ[var])
    new = Path.home() / ".spyspotter"
    if not new.exists():
        for old in (".snoopspotter", ".detector"):
            if (Path.home() / old).exists():
                return Path.home() / old
    return new


HOME = _home()
CFG, KEY, DB, CACHE = HOME / "config.json", HOME / "private.key", HOME / "detections.sqlite", HOME / "cache"
ACCOUNT = HOME / "account.json"     # a contributor's anonymous account (the key IS the account)
OUI_DB = HOME / "oui.tsv"           # IEEE MAC registries, built by spy oui --update (tools/oui.py)
SIGKEY = HOME / "sigsign.key"       # the PROJECT's signature-bundle signing key (Ed25519 seed): maintainers only
OSM_CACHE = CACHE / "osm" / "nodes.json"   # mapped ALPRs / gunshot detectors, spy osm-fetch (tools/osm.py)


# ======================================================================== database
def db():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    con = sqlite3.connect(DB)
    con.execute("""CREATE TABLE IF NOT EXISTS records (
        dev TEXT, seq INTEGER, time TEXT, lat REAL, lon REAL, sensor TEXT, category TEXT, json TEXT,
        PRIMARY KEY (dev, seq))""")
    con.execute("CREATE TABLE IF NOT EXISTS batches (name TEXT PRIMARY KEY, records INTEGER)")
    contrib.init_db(con)
    # one-time upgrade from the pre-SSDF 'det' table
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='det'").fetchone():
        cols = ["dev", "seq", "t", "lat", "lon", "src", "type", "id", "rssi", "msg"]
        for row in con.execute(f"SELECT {','.join(cols)} FROM det").fetchall():
            store(con, ssdf.from_legacy(dict(zip(cols, row))))
        con.execute("ALTER TABLE det RENAME TO det_legacy")
        con.commit()
    return con


def store(con, r):
    ll = ssdf.latlon(r) or (None, None)
    cur = con.execute("INSERT OR IGNORE INTO records VALUES (?,?,?,?,?,?,?,?)",
                      (r["device"]["id"], int(r["seq"]), r.get("time"), ll[0], ll[1], r["sensor"], r["category"],
                       json.dumps(r, separators=(",", ":"))))
    return cur.rowcount


def all_records(con, where="", args=()):
    return [json.loads(j) for (j,) in con.execute(f"SELECT json FROM records {where} ORDER BY time, dev, seq", args)]


def load_cfg():
    if not CFG.exists():
        sys.exit(f"No config at {CFG}. Run: spy keygen")
    return json.loads(CFG.read_text())


# ======================================================================== keygen / pull
def cmd_keygen(a):
    from nacl.public import PrivateKey
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    if KEY.exists() and not a.force:
        sys.exit(f"{KEY} already exists. Use --force to replace it (old batches become unreadable).")
    sk = PrivateKey.generate()
    KEY.write_bytes(bytes(sk)); os.chmod(KEY, 0o600)
    if not CFG.exists():
        CFG.write_text(json.dumps({"url": "https://opengovernment.io/surveillance/dav/device/",
                                   "user": "device", "password": "PASTE_FROM_VPS_SETUP",
                                   "contrib": {"url": "https://opengovernment.io/surveillance/dav/contrib-admin/",
                                               "user": "contrib", "password": "PASTE_FROM_CONTRIB_SETUP"}},
                                  indent=2))
        os.chmod(CFG, 0o600)
    pk = bytes(sk.public_key)
    print(f"Private key: {KEY}  (back it up offline; never copy it to the VPS or the device)")
    print(f"Config:      {CFG}  (fill in the device password)\n\nPublic key for the device (setup page, or spy setup --public-key):")
    print(" ", base64.b64encode(pk).decode())
    print(f"\nFor contributor uploads, put the base64 key in {contrib.PROJECT_JSON} as public_key and commit it.")


def _list_remote(cfg, with_times=False):
    import requests
    from email.utils import parsedate_to_datetime
    r = requests.request("PROPFIND", cfg["url"], auth=(cfg["user"], cfg["password"]), headers={"Depth": "1"}, timeout=30)
    r.raise_for_status()
    ns = {"D": "DAV:"}
    out = {}
    for resp in ET.fromstring(r.content).findall("D:response", ns):
        href = unquote(resp.find("D:href", ns).text)
        if resp.find(".//D:collection", ns) is None and href.endswith(".bin"):
            lm = resp.find(".//D:getlastmodified", ns)
            ts = parsedate_to_datetime(lm.text).timestamp() if lm is not None and lm.text else time.time()
            out[href.rstrip("/").split("/")[-1]] = ts
    return out if with_times else sorted(out)


def cmd_pull(a):
    if a.contrib:
        return _pull_contrib(a)
    from nacl.public import PrivateKey, SealedBox
    box = SealedBox(PrivateKey(KEY.read_bytes()))
    con = db(); CACHE.mkdir(parents=True, exist_ok=True)
    seen = {r[0] for r in con.execute("SELECT name FROM batches")}
    if a.from_dir:
        files = {p.name: p for p in Path(a.from_dir).glob("*.bin")}
        names, fetch = sorted(files), (lambda n: files[n].read_bytes())
    else:
        import requests
        cfg = load_cfg(); names = _list_remote(cfg)
        def fetch(n):
            r = requests.get(urljoin(cfg["url"], n), auth=(cfg["user"], cfg["password"]), timeout=60)
            r.raise_for_status(); return r.content
    new = recs = bad = 0
    for n in names:
        if n in seen and not a.recheck:
            continue
        try:
            blob = fetch(n)
        except Exception as e:
            bad += 1; print(f"  ! could not download {n}: {e.__class__.__name__}"); continue
        (CACHE / n).write_bytes(blob)
        try:
            k = 0
            lines = box.decrypt(blob).decode("utf-8").splitlines()
            if any(l.startswith("#SEAL1 ") for l in lines):      # the device keeps a sealed log (seal_log): open it too
                import seclog
                lines, _ = seclog.open_sealed(lines, KEY.read_bytes())
            for line in lines:
                if line.strip().startswith("{"):
                    store(con, ssdf.normalize(json.loads(line))); k += 1
            con.execute("INSERT OR REPLACE INTO batches VALUES (?,?)", (n, k)); recs += k; new += 1
        except Exception as e:                      # wrong key, truncated upload, tampering
            bad += 1; print(f"  ! could not read {n}: {e.__class__.__name__}")
    con.commit()
    total = con.execute("SELECT COUNT(*) FROM records").fetchone()[0]
    print(f"{new} new batches, {recs} records read, {bad} failed. {total} records in {DB}")


def _pull_contrib(a):
    """Contributors' batches: decrypt, check the signature, credit the account (server receive time)."""
    priv = KEY.read_bytes()
    con = db(); (CACHE / "contrib").mkdir(parents=True, exist_ok=True)
    seen = {r[0] for r in con.execute("SELECT name FROM batches WHERE name LIKE 'contrib/%'")}
    if a.from_dir:
        files = {p.name: p for p in Path(a.from_dir).glob("*.bin")}
        times = {n: p.stat().st_mtime for n, p in files.items()}
        fetch = lambda n: files[n].read_bytes()
    else:
        import requests
        cfg = load_cfg().get("contrib")
        if not cfg:
            sys.exit(f'No "contrib" section in {CFG} (url, user, password from server/contrib_setup.sh)')
        times = _list_remote(cfg, with_times=True)
        def fetch(n):
            r = requests.get(urljoin(cfg["url"], n), auth=(cfg["user"], cfg["password"]), timeout=60)
            r.raise_for_status(); return r.content
    new = recs = dropped = bad = 0
    accts = set()
    for n in sorted(times):
        if not contrib.BATCH_NAME_RE.match(n) or (f"contrib/{n}" in seen and not a.recheck):
            continue
        try:
            blob = fetch(n)
            (CACHE / "contrib" / n).write_bytes(blob)
            acct, pk, meta = contrib.open_batch(blob, priv)
        except Exception as e:
            bad += 1; print(f"  ! {n}: {e}"); continue
        k, d = contrib.store_batch(con, acct, pk, meta, contrib.iso(times[n]))
        con.execute("INSERT OR REPLACE INTO batches VALUES (?,?)", (f"contrib/{n}", k))
        new += 1; recs += k; dropped += d; accts.add(acct)
    con.commit()
    print(f"{new} contributor batches from {len(accts)} accounts: {recs} records stored, {dropped} dropped "
          f"(not fixed infrastructure, no position, or invalid), {bad} rejected.")


# ======================================================================== contributing (docs/CONTRIBUTE.md)
def _load_account():
    if not ACCOUNT.exists():
        sys.exit(f"No account yet. Make one: spy account --new [--name NAME]   ({ACCOUNT})")
    try:
        return contrib.check_account(json.loads(ACCOUNT.read_text()))
    except ValueError as e:
        sys.exit(f"{ACCOUNT}: {e}")


def _save_account(acct):
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    ACCOUNT.write_text(json.dumps(acct, indent=2)); os.chmod(ACCOUNT, 0o600)


def cmd_account(a):
    if a.listed and a.unlisted:
        sys.exit("--listed or --unlisted, not both")
    if a.new or a.restore:
        if ACCOUNT.exists() and not a.force:
            sys.exit(f"{ACCOUNT} already exists. --force replaces it (back it up first: it is your account).")
        if a.new and not a.restore and not contrib.clean_name(a.name):
            sys.exit('--new needs --name: your anonymous ID, a name only you use (3-24 letters, digits, spaces, _ . -; not "anon")')
        try:
            acct = (contrib.check_account(json.loads(Path(a.restore).read_text())) if a.restore
                    else contrib.new_account(a.name, not a.unlisted))
        except ValueError as e:
            sys.exit(str(e))
        _save_account(acct)
        print("Restored." if a.restore else "Made a new anonymous account.", f"Saved in {ACCOUNT}")
        if not a.restore:
            print("  No e-mail, no password: this file IS the account. Back it up; lose it and you start at zero.")
    acct = _load_account()
    changed = False
    if a.name is not None and not a.new:
        if contrib.clean_name(a.name) is None:
            sys.exit('name: your anonymous ID, 3-24 letters, digits, spaces, _ . - (start and end with a letter or digit; not "anon")')
        acct["name"] = contrib.clean_name(a.name); changed = True
    if (a.listed or a.unlisted) and not a.new:
        acct["listed"] = bool(a.listed); changed = True
    if changed:
        _save_account(acct); print("Saved. The change reaches the leaderboard with your next upload.")
    if a.export:
        Path(a.export).write_text(json.dumps(acct, indent=2)); print(f"Backup written to {a.export} (keep it private)")
    aid = contrib.account_id(contrib.public_key(acct))
    print(f"Account {aid}: shown as \"{contrib.display(aid, acct.get('name'))}\", "
          f"{'listed on' if acct.get('listed', True) else 'left off'} the leaderboard")


def cmd_upload(a):
    acct = _load_account()
    if not contrib.clean_name(acct.get("name")):
        sys.exit('Your account has no anonymous ID yet. Pick one first: spy account --name "ID"')
    try:
        pk = contrib.project_key(a.public_key)
    except ValueError as e:
        sys.exit(str(e))
    recs, n_other = contrib.public_only(ssdf.load(a.files))
    print(f"{len(recs)} fixed-infrastructure detections to send; {n_other} other records stay on this computer.")
    if not recs:
        return
    batches = [contrib.make_batch(c, acct, pk) for c in contrib.chunks(recs)]
    if a.save_dir:
        out = Path(a.save_dir); out.mkdir(parents=True, exist_ok=True)
        for b in batches:
            (out / contrib.batch_name()).write_bytes(b)
        print(f"{len(batches)} sealed batches written to {out}"); return
    import requests
    base = a.url if a.url.endswith("/") else a.url + "/"
    for i, b in enumerate(batches, 1):
        r = requests.put(base + contrib.batch_name(), data=b, timeout=60,
                         headers={"Content-Type": "application/octet-stream"})
        if r.status_code not in (200, 201, 204):
            sys.exit(f"upload {i}/{len(batches)} failed: HTTP {r.status_code}")
    print(f"Sent {len(batches)} sealed batch(es). Only the project's offline key can read them.")


def cmd_leaderboard(a):
    con = db()
    for h in a.hide or []:
        con.execute("UPDATE accounts SET hidden=1 WHERE id=?", (h,))
    for h in a.unhide or []:
        con.execute("UPDATE accounts SET hidden=0 WHERE id=?", (h,))
    con.commit()
    if a.accounts:
        for aid, name, listed, hidden, first in con.execute(
                "SELECT id, name, listed, hidden, first_received FROM accounts ORDER BY first_received"):
            n = con.execute("SELECT COUNT(*) FROM credits WHERE account=?", (aid,)).fetchone()[0]
            print(f"{aid}  {contrib.display(aid, name):30} {n:6} records  since {first[:7]}"
                  f"{'  unlisted' if not listed else ''}{'  HIDDEN' if hidden else ''}")
        return
    if not a.sites:
        sys.exit("--sites: the reviewed GeoJSON you publish (spy export-public, after checking each point)")
    board = contrib.leaderboard(con, contrib.load_sites(a.sites), a.radius)
    Path(a.out).write_text(json.dumps(board, indent=1))
    print(f"{board['confirmed_sites']} confirmed sites, {board['credited']} credited to contributors, "
          f"{len(board['entries'])} on the board -> {a.out}")


# ======================================================================== import / dump
def cmd_import(a):
    con = db(); added = skipped = 0
    for r in ssdf.load(a.files):
        if store(con, r): added += 1
        else: skipped += 1
    con.commit()
    print(f"{added} records added, {skipped} already present. {DB}")


def _serial(port, baud=115200):
    try:
        import serial
    except ImportError:
        sys.exit("pip install pyserial")
    return serial.Serial(port, baud, timeout=1)


def cmd_dump(a):
    """The flash log (up to ~4 MB, firmware/lib/common/logring.h). Gives up only after --timeout seconds with
    no data at all, so a big log takes as long as it needs. Reads raw bytes and splits lines itself: a
    readline() timeout could cut a record in two."""
    s = _serial(a.port); time.sleep(1.5); s.reset_input_buffer()
    s.timeout = 0.2
    s.write(b"dump\n")
    lines, on, done, buf, got, shown = [], False, False, b"", 0, 0
    last = time.time()
    while not done:
        chunk = s.read(max(1, s.in_waiting))
        if not chunk:
            if time.time() - last > a.timeout:
                break
            continue
        last = time.time(); buf += chunk
        *whole, buf = buf.split(b"\n")
        for raw in whole:
            l = raw.decode("utf-8", "replace").strip()
            if l == "#BEGIN-DUMP": on = True; continue
            if l == "#END-DUMP": done = True; break
            if on:
                got += len(raw) + 1
                if l.startswith("{") or l.startswith("#SEAL1 ") or l.startswith("#E "): lines.append(l)   # sealed logs too
        if on and got - shown >= 256 * 1024:
            shown = got; print(f"  {got // 1024} KB, {len(lines)} records...", file=sys.stderr)
    if not on:
        sys.exit(f"No reply from {a.port} in {a.timeout:g} s. Is it a Mini or Dongle, and is no other program "
                 "(a viewer page, a serial monitor) using the port?")
    Path(a.out).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    print(f"{len(lines)} records -> {a.out}")
    if not done:
        print(f"  ! the log stopped after {got // 1024} KB without its end mark: the file may be missing the newest "
              "records. Try again.", file=sys.stderr)
    if a.import_:
        a.files = [a.out]; cmd_import(a)


# ======================================================================== validate / convert
# ======================================================================== signature updates (tools/sigbundle.py)
def cmd_sigkey(a):
    """The project's key for signing signatures.bin. Devices only take bundles signed with it."""
    import sigbundle
    from nacl.signing import SigningKey
    if a.new:
        HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
        if SIGKEY.exists() and not a.force:
            sys.exit(f"{SIGKEY} already exists. --force replaces it: every device built with the old key stops taking updates.")
        SIGKEY.write_bytes(bytes(SigningKey.generate())); os.chmod(SIGKEY, 0o600)
        print(f"Signing key: {SIGKEY}  (back it up offline; whoever has it can change what every device detects)")
    if not SIGKEY.exists():
        sys.exit(f"No signing key at {SIGKEY}. Make one with: spy sigkey --new")
    pk = bytes(SigningKey(SIGKEY.read_bytes()).verify_key)
    print("public key:", base64.b64encode(pk).decode())
    if a.pin:
        sigbundle.KEY_HEADER.write_text(sigbundle.key_header(pk))
        print(f"pinned in {sigbundle.KEY_HEADER}: commit it and release firmware. Devices on older firmware keep refusing bundles.")
    else:
        pinned = sigbundle.pinned_key()
        print("firmware source:", "no key pinned yet (spy sigkey --pin)" if pinned is None else
              "this key is pinned" if pinned == pk else "a DIFFERENT key is pinned")


def cmd_sigs(a):
    import sigbundle
    pinned = sigbundle.pinned_key()
    if a.build:
        from nacl.signing import SigningKey
        if not SIGKEY.exists():
            sys.exit(f"No signing key at {SIGKEY}. Make one with: spy sigkey --new  (then --pin and release firmware)")
        sk = SigningKey(SIGKEY.read_bytes())
        blob = sigbundle.build(sk, a.version)
        Path(a.build).write_bytes(blob)
        info = sigbundle.parse(blob, bytes(sk.verify_key))
        print(f"{len(info['labels'])} signatures, table version {info['version']}, {len(blob)} bytes -> {a.build}")
        if pinned != bytes(sk.verify_key):
            print("  WARNING: the firmware source pins " + ("no key" if pinned is None else "a different key")
                  + ": devices will refuse this file (spy sigkey --pin)")
        return
    if a.info:
        try:
            info = sigbundle.parse(Path(a.info).read_bytes(), pinned)
        except sigbundle.BadBundle as e:
            sys.exit(f"{a.info}: {e}")
        print(f"{a.info}: table version {info['version']}, {len(info['labels'])} signatures, {info['cats']} categories")
        print("  " + ", ".join(f"{k} {v}" for k, v in info["counts"].items()))
        print("  signature: " + ("valid for the key pinned in the firmware source" if pinned else
                                 "NOT CHECKED (no key is pinned in firmware/lib/signatures/sigkey.h)"))
        return
    if not a.port:
        sys.exit("give --build FILE, --info FILE, or --port with --send FILE / --remove / nothing (shows what the device uses)")
    d = DeviceLink(a.port)
    if a.send:
        blob = Path(a.send).read_bytes()
        r = d.send({"cmd": "sigs", "op": "begin", "size": len(blob)})
        for piece in sigbundle.chunks(blob) if r.get("ok") else []:
            r = d.send({"cmd": "sigs", "op": "data", "b64": piece})
            if not r.get("ok"):
                break
        if r.get("ok"):
            r = d.send({"cmd": "sigs", "op": "end"}, timeout=15)
        if not r.get("ok"):
            sys.exit(f"not accepted: {r.get('error', 'no answer')}. The device keeps the signatures it had.")
        if r.get("warning"):
            print("warning: " + r["warning"])
    elif a.remove:
        r = d.send({"cmd": "sigs", "op": "remove"})
    else:
        r = d.send({"cmd": "sigs", "op": "info"})
    s = r.get("signatures")
    if not s:
        sys.exit("this firmware has no signature updates (needs 0.9.0)")
    print(f"in use: table version {s['version']}, {s['count']} signatures, "
          + ("from an update file" if s["bundle"] else "built into the firmware")
          + ("" if s.get("updates") else "; this firmware build takes no updates (no key pinned)")
          + (f"; bridge: {s['bridge'] or 'not sent yet'}" if "bridge" in s else ""))


def _raw_lines(files):
    out = []
    for f in files:
        out += Path(f).read_text(encoding="utf-8", errors="replace").splitlines()
    return out


def cmd_verify(a):
    """Hash chain + signed anchors (tools/seclog.py). Works on the device's own lines: not on exports."""
    import seclog
    lines = _raw_lines(a.files)
    if any(l.startswith("#E ") for l in lines):
        sys.exit("this log is sealed: run  spy open FILE -o plain.jsonl  first, then verify plain.jsonl")
    rep = seclog.verify(lines)
    if not rep:
        sys.exit("no records found")
    bad = False
    for dev, d in sorted(rep.items()):
        print(f"{dev}: {d['records']} records, {d['chained']} chained")
        if not d["chained"]:
            print("  no hash chain: written by firmware before 0.7.0, or rewritten by a tool. Nothing to check.")
            continue
        print("  starts at the device's first chained record" if d["start"] == "genesis" else
              f"  starts at record {d['start']}: earlier records are not in this file")
        if d["anchored_to"]:
            print(f"  signed anchors: {d['anchors']}; unbroken and signed up to record {d['anchored_to']}"
                  + (f"; {d['after_anchor']} later records are linked but not yet signed" if d["after_anchor"] else ""))
        else:
            print("  no valid signed anchor: the links are consistent, but anyone could have rebuilt them")
        for k in d["keys"]:
            print(f"  device key {k}  (fingerprint {seclog.fingerprint(k)}; compare with: spy setup --port ... --status)")
        if a.key and d["keys"] and a.key not in d["keys"]:
            d["problems"].append("signed by a different key than --key")
        for p in d["problems"]:
            print("  PROBLEM: " + p)
        bad = bad or bool(d["problems"])
    print("\nThis shows whether records were changed after the device wrote them. It does not show that a detection "
          "was right,\nor that nothing was cut off the end after the last signed anchor.")
    sys.exit(1 if bad else 0)


def cmd_open(a):
    """Decrypt a sealed log (seal_log setting) with the owner's private key."""
    import seclog
    if not KEY.exists():
        sys.exit(f"No private key at {KEY}. It is made by: spy keygen (the device needs its public half as recipient_pk)")
    lines, st = seclog.open_sealed(_raw_lines(a.files), KEY.read_bytes())
    if not st["sealed"] and not st["failed"]:
        sys.exit("nothing sealed in there: the file is already plain")
    Path(a.out).write_text("".join(l + "\n" for l in lines), encoding="utf-8")
    print(f"{st['sealed']} records opened -> {a.out}" + (f", {st['plain']} were already plain" if st["plain"] else ""))
    if st["failed"]:
        print(f"{st['failed']} lines could NOT be opened: sealed to a different key, or damaged")
    print("PRIVATE: the opened file shows where you were. Check it with: spy verify " + a.out)
    sys.exit(1 if st["failed"] else 0)


def cmd_validate(a):
    bad = total = 0
    for src, n, obj in ssdf.iter_lines(a.files):
        total += 1
        try:
            if isinstance(obj, Exception): raise obj
            errs = ssdf.validate(obj) if "ssdf" in obj else ["legacy pre-0.3.0 record (readable, not SSDF)"]
        except ssdf.Invalid as e:
            errs = [str(e)]
        if errs:
            bad += 1
            if bad <= a.max_errors:
                print(f"{src}:{n}: " + "; ".join(errs))
    if not ssdf._schema_validator():
        print("(jsonschema not installed: ran basic checks only; pip install jsonschema)")
    print(f"{total} records, {bad} with problems")
    sys.exit(1 if bad else 0)


def _out_path(base, fmt):
    return str(Path(base).with_suffix("")) + exporters.EXT[fmt] if fmt != "rfparty" else str(Path(base).with_suffix("")) + "_rfparty"


def _privacy_note(fmt):
    if fmt == "wigle":
        print("  note: uploading to wigle.net publishes these MACs and your route. Review first.")
    elif fmt != "jsonl":
        print("  PRIVATE: this file shows where you were.")


def _oui_db(path=None):
    p = Path(path) if path else OUI_DB
    if not p.exists():
        sys.exit(f"no vendor database at {p}: run  spy oui --update  (downloads the IEEE listings, ~5 MB)\n"
                 f"or  spy oui --from DIR  with oui.csv, mam.csv, oui36.csv and iab.csv saved from standards-oui.ieee.org")
    return oui.Db(p)


def _tag_all(recs, db):
    tagged, counts = [], {}
    for r in recs:
        r2, outcome = oui.tag(r, db)
        tagged.append(r2)
        if ssdf.mac(r):
            counts[outcome] = counts.get(outcome, 0) + 1
    return tagged, counts


_OUTCOME_TEXT = {oui.VENDOR: "named by the IEEE registry", oui.RANDOMIZED: "randomized (random BLE or locally administered)",
                 oui.UNLISTED: "not in the registry", oui.BLE: "BLE, address type unknown (firmware before 0.5.1)",
                 oui.NO_MAC: "not a unicast MAC"}


def cmd_oui(a):
    if a.update or a.from_dir:
        if a.from_dir:
            n = oui.import_dir(a.from_dir, OUI_DB, fetched=a.fetched)
        else:
            print("downloading the IEEE MA-L, MA-M, MA-S and IAB listings from standards-oui.ieee.org ...")
            n = oui.build(oui.fetch(CACHE / "oui"), OUI_DB)
        print(f"{n} assignments -> {OUI_DB}")
    db = _oui_db(a.db)
    if not a.macs:
        print(f"{db.path}: {len(db)} assignments, IEEE listings fetched {db.fetched}")
        for s in db.sources:
            print("  " + s)
    for m in a.macs:
        outcome, v = oui.classify({"sensor": "wifi", "target": {"mac": m.lower().replace("-", ":")}}, db)
        print(f"{m}  " + (f"{v['name']}  ({v['registry']} {v['prefix']})" if v else _OUTCOME_TEXT[outcome]))


def cmd_vendors(a):
    db = _oui_db(a.db)
    recs, counts = _tag_all(ssdf.load(a.files), db)
    by = {}
    for r in recs:
        v = (r.get("target") or {}).get("vendor")
        if v and ssdf.is_detection(r):
            row = by.setdefault(v["name"], {"records": 0, "macs": set(), "cats": set()})
            row["records"] += 1; row["macs"].add(ssdf.mac(r)); row["cats"].add(r["category"])
    print(f"{'vendor (IEEE registrant)':40} {'records':>7} {'MACs':>5}  categories")
    for name, row in sorted(by.items(), key=lambda kv: -kv[1]["records"]):
        print(f"{name[:40]:40} {row['records']:>7} {len(row['macs']):>5}  {','.join(sorted(row['cats']))}")
    print("\nrecords with a MAC: " +", ".join(f"{n} {_OUTCOME_TEXT[k]}" for k, n in sorted(counts.items())))
    print(f"(IEEE listings fetched {db.fetched}. A vendor is who registered the address block, usually the radio "
          f"module maker, not who runs the device.)")
    if a.out:
        exporters.to_jsonl(recs, a.out)
        print(f"{len(recs)} records -> {a.out}  PRIVATE: contains MACs and your track.")


def cmd_convert(a):
    every = ssdf.load(a.files)
    if a.vendors:
        every, counts = _tag_all(every, _oui_db(a.db))
        print(f"vendors: {counts.get(oui.VENDOR, 0)} of {sum(counts.values())} MACs named by the IEEE registry")
    for fmt in a.to.split(","):
        if fmt not in exporters.PRIVATE_FORMATS:
            sys.exit(f"unknown format {fmt!r}; pick from {', '.join(exporters.PRIVATE_FORMATS)}")
        keep_status = a.include_status or fmt in ("gpx", "rfparty", "jsonl")   # status records carry the track
        recs = every if keep_status else [r for r in every if ssdf.is_detection(r)]
        out = a.out if a.out and len(a.to.split(",")) == 1 else _out_path(a.out or a.files[0], fmt)
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        print(f"{fmt}: {exporters.PRIVATE_FORMATS[fmt](recs, out)} -> {out}")
        _privacy_note(fmt)


def cmd_export(a):
    recs = all_records(db())
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    for fmt in a.formats.split(","):
        p = out / ("detections" + exporters.EXT[fmt]) if fmt != "rfparty" else out / "rfparty"
        print(f"{fmt}: {exporters.PRIVATE_FORMATS[fmt](recs, p)} -> {p}")
    print("PRIVATE: these files show where you were. Publish only export-public output.")


def _zones(a):
    zones = []
    for z in a.exclude or []:
        lat, lon, rad = map(float, z.split(","))
        zones.append(((lat, lon), rad))
    return zones


def _public(a):
    recs = ssdf.load(a.files) if a.files else all_records(db())
    try:
        return exporters.public_clusters(recs, a.categories.split(","), a.radius, a.min_hits, _zones(a)), len(recs)
    except ValueError as e:
        sys.exit(str(e))


def cmd_export_public(a):
    cl, n = _public(a)
    print(f"{n} records -> {exporters.to_public_geojson(cl, a.out, a.radius, a.with_counts)} in {a.out}")
    if not a.exclude:
        print("  tip: add --exclude LAT,LON,RADIUS_M around home/work so routine places can't be inferred")


def _osm_cache(need=True):
    import osm
    c = osm.Cache(OSM_CACHE)
    if need and not len(c):
        sys.exit(f"No OSM data in {OSM_CACHE}. Run: spy osm-fetch --bbox WEST,SOUTH,EAST,NORTH")
    return c


def cmd_export_osm(a):
    cl, n = _public(a)
    if a.skip_mapped:
        import osm
        cache = _osm_cache()
        cl, mapped = osm.split_mapped(cl, list(cache.nodes.values()), a.within)
        print(f"{len(cl)} new, {len(mapped)} already mapped within {a.within:g} m "
              f"({len(cache)} OSM nodes, last fetched {cache.fetches[-1]['date']})")
    print(f"{n} records -> {exporters.to_osm(cl, a.out)} in {a.out}")
    print("  Open in JOSM, check against existing DeFlock nodes and street imagery, move each to the real pole.")


def cmd_osm_fetch(a):
    import osm
    cache = _osm_cache(need=False)
    try:
        if a.from_file:
            n = cache.add(osm.parse(json.loads(Path(a.from_file).read_text(encoding="utf-8"))), a.from_file)
        elif a.bbox:
            bbox = tuple(float(x) for x in a.bbox.split(","))
            if len(bbox) != 4:
                raise ValueError("--bbox needs WEST,SOUTH,EAST,NORTH")
            print(f"asking {osm.OVERPASS_URL} for mapped ALPRs and gunshot detectors in {a.bbox} "
                  "(the box is all that is sent) ...")
            n = cache.add(osm.parse(osm.fetch(bbox)), osm.OVERPASS_URL, bbox)
        else:
            n = None
    except (ValueError, OSError) as e:
        sys.exit(f"osm-fetch: {e}")
    if n is not None:
        cache.save()
        print(f"{n} nodes read; {len(cache)} in {OSM_CACHE}")
    else:
        print(f"{OSM_CACHE}: {len(cache)} nodes")
        for f in cache.fetches:
            print(f"  {f['date']}  {f['nodes']:>6} nodes  {f['bbox'] or ''}  {f['source']}")
    by = {}
    for nd in cache.nodes.values():
        by[nd["category"]] = by.get(nd["category"], 0) + 1
    print("  " + ", ".join(f"{k} {v}" for k, v in sorted(by.items())) if by else "  (empty)")
    print("  " + osm.LICENSE)


def cmd_osm_overlay(a):
    import osm
    try:
        if a.from_file:
            data = json.loads(Path(a.from_file).read_text(encoding="utf-8"))
        else:
            print(f"asking {osm.OVERPASS_URL} for every mapped ALPR and gunshot detector (only the query is sent; "
                  "about 60 MB, a few minutes) ...")
            data = osm.fetch(None, timeout=300)
        ov = osm.overlay(osm.parse(data), (data.get("osm3s") or {}).get("timestamp_osm_base"))
    except (ValueError, OSError) as e:
        sys.exit(f"osm-overlay: {e}  (a busy Overpass server answers 502/504: wait and run it again)")
    bad = osm.overlay_problems(ov)
    if bad or not ov["count"]:
        sys.exit("osm-overlay: " + ("; ".join(bad) or "no nodes in the answer"))
    Path(a.out).write_text(json.dumps(ov, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{ov['count']} sites (OpenStreetMap as of {ov['osm_base']}) -> {a.out}: "
          + ", ".join(f"{k} {len(v['lon'])}" for k, v in ov["cats"].items()))
    print("  " + osm.LICENSE)


def cmd_sites(a):
    import osm, sites
    if not a.from_ and not a.osm:
        sys.exit("sites: give --from cameras.geojson and/or --osm")
    mine = [s for f in a.from_ or [] for s in sites.from_geojson(f)]
    mapped = list(_osm_cache().nodes.values()) if a.osm else []
    extra, dup = osm.split_mapped(mine, mapped, a.within) if mapped else (mine, [])
    blob = sites.pack(mapped + extra)
    Path(a.out).write_bytes(blob)
    n = len(sites.unpack(blob))
    print(f"{n} sites -> {a.out} ({len(blob)} bytes): {len(mapped)} from OSM, {len(extra)} of your own"
          + (f", {len(dup)} of yours left out as already mapped" if dup else ""))
    print("  Copy it to the SD card as sites.bin. PRIVATE if it holds your own unreviewed finds."
          + ("\n  Built with OSM data: " + osm.LICENSE if mapped else ""))


def cmd_pinpoint(a):
    import pinpoint
    cats = a.categories.split(",")
    try:
        pinpoint.pinpoint([], cats)                     # refuse other categories before reading anything
    except ValueError as e:
        sys.exit(f"pinpoint: {e}")
    recs = ssdf.load(a.files) if a.files else all_records(db())
    res = pinpoint.pinpoint(recs, cats, a.n, min_samples=a.min_samples, max_acc=a.max_acc)
    if not res:
        sys.exit("pinpoint: no fixed-camera records with a position, signal strength and MAC")
    for r in res:
        where = f"{r['lat']:.5f},{r['lon']:.5f}"
        if "skipped" in r:
            print(f"  {r['category']:<12} {r['mac']}  ~{where} (strongest sample)  {r['samples']} sample{'s' * (r['samples'] != 1)}")
        else:
            print(f"  {r['category']:<12} {r['mac']}  {where} +/-{r['radius_m']} m  {r['samples']} samples, "
                  f"{r['days']} day{'s' * (r['days'] != 1)}, {r['mad_db']:g} dB typical miss, 1 m power {r['p1_dbm']:g} dBm")
        for note in pinpoint.notes(r):
            print(f"      {note}")
    if a.out:
        print(f"{pinpoint.to_geojson(res, a.out, a.n)} -> {a.out}")
    print(f"PRIVATE (built from your track, has MACs). Model: path-loss n={a.n:g}; the radius covers these samples "
          "under this model only. Check against street imagery before mapping anything.")


def _report_records(a):
    recs = ssdf.load(a.files) if a.files else all_records(db())
    if not recs:
        sys.exit("no records: give .jsonl files, or spy import some first")
    return recs


def cmd_report(a):
    import report
    html, s = report.build(_report_records(a), a.title, a.redact, a.radius, a.min_hits)
    Path(a.out).write_text(html, encoding="utf-8")
    print(f"{s['records']} records -> {s['sites']} suspected sites, {s['events']} other events in {a.out}")
    if a.pdf:
        try:
            report.to_pdf(a.out, a.pdf)
        except ImportError:
            sys.exit("--pdf needs: pip install playwright && python -m playwright install chromium")
        print(f"PDF -> {a.pdf}")
    print("Redacted: no route or identifiers. Still read it before sharing." if a.redact else
          "PRIVATE: shows where you were, exact times and MACs. Use --redact for a copy to share.")


def cmd_request(a):
    import report
    found = report.find_sites(_report_records(a), a.radius, a.min_hits)
    found = [s for s in found if s["category"] in report.REQUEST_DEVICE]
    if a.site is None:
        print("  #  kind           approx. position       seen")
        for s in found:
            print(f"{s['n']:>3}  {s['category']:<13}  {s['lat']:.4f}, {s['lon']:.4f}   {report._span(s, True)}")
        print("Draft a request with: spy request --site N --agency \"...\" [--state ct]")
        return
    site = next((s for s in found if s["n"] == a.site), None)
    if not site:
        sys.exit(f"no site {a.site}; run spy request without --site to list them")
    if not a.agency:
        sys.exit("--agency is needed: name the agency you think runs it (the tool can't know)")
    path, exact = report.template_for(a.state)
    text = report.fill_request(site, a.agency, a.requester or "", a.state)
    Path(a.out).write_text(text, encoding="utf-8")
    print(f"draft -> {a.out}  (template {path.name})")
    if not exact:
        print(f"  no template for {a.state!r}: generic text used, add your state's public-records law")
    print("  A DRAFT, not legal advice: check the law cited, the agency and the wording before sending.\n"
          "  It gives an approximate camera position and month, nothing about you except what you add.")


# ======================================================================== setup (docs/SETUP.md)
class DeviceLink:
    """The JSON setup protocol over USB: send {"cmd":...}, read the '#CFG {...}' reply (firmware handleConfig)."""
    def __init__(self, port, baud=115200):
        self.s = _serial(port, baud)
        time.sleep(1.5)                     # boards reset when the port opens
        self.s.reset_input_buffer()

    def send(self, obj, timeout=4.0):
        self.s.write((json.dumps(obj) + "\n").encode())
        end = time.time() + timeout
        while time.time() < end:
            line = self.s.readline().decode("utf-8", "replace").strip()
            if line.startswith("#CFG "):
                msg = json.loads(line[5:])
                if msg.get("cmd") in (obj.get("cmd"), None) or msg.get("board") == "bridge":
                    return msg
        raise TimeoutError("the device didn't answer (is this the scanner board's port?)")


def _ask(prompt, default=""):
    v = input(f"{prompt}" + (f" [{default}]" if default not in ("", None) else "") + ": ").strip()
    return v if v else default


def _net(ssid, pw):
    """One upload_networks entry. No 'pass' key = keep the saved password (open network if none)."""
    if pw and not 8 <= len(pw) <= 64:
        sys.exit(f"password for {ssid}: Wi-Fi passwords are 8-64 characters")
    return {"ssid": ssid, "pass": pw} if pw else {"ssid": ssid}


def _ask_networks(cur):
    import getpass
    saved = [n["ssid"] for n in cur.get("upload_networks") or []]
    print("\nWi-Fi for uploading: networks the bridge joins on its own to upload the log (home Wi-Fi,")
    print("phone hotspot; 2.4 GHz only). Up to 3." + (f" Saved: {', '.join(saved)}." if saved else "")
          + " (Needs firmware 0.12.0 on both boards.)")
    if saved and _ask("Change them? y/N", "n").lower() not in ("y", "yes"):
        return None
    nets = []
    while len(nets) < 3:
        ss = _ask(f"Network {len(nets) + 1} Wi-Fi name (Enter = done)")
        if not ss: break
        if len(ss) > 32: print("  at most 32 characters"); continue
        if any(n["ssid"] == ss for n in nets): print("  already listed"); continue
        keep = ss in saved
        pw = getpass.getpass("  password" + (" (Enter = keep saved)" if keep else " (Enter = open network)") + ": ")
        if pw and not 8 <= len(pw) <= 64: print("  Wi-Fi passwords are 8-64 characters"); continue
        nets.append(_net(ss, pw))
    return nets


def _settings_from_args(a, has):
    import getpass
    out = {}
    if a.name is not None: out["name"] = a.name
    if a.volume is not None: out["volume"] = a.volume
    if a.brightness is not None: out["brightness"] = a.brightness
    for key in ("silent", "leds", "screen", "vibrate", "sites", "seal_log", "samples"):   # --silent/--no-silent etc.; None = leave as is
        if getattr(a, key) is not None: out[key] = getattr(a, key)
    if a.site_radius is not None: out["site_radius"] = a.site_radius
    if a.gps_baud is not None: out["gps_baud"] = a.gps_baud
    if a.rayhunter_ssid is not None: out["rayhunter_ssid"] = a.rayhunter_ssid
    if a.rayhunter_pass: out["rayhunter_pass"] = getpass.getpass("Rayhunter hotspot Wi-Fi password: ")
    if a.public_key is not None: out["recipient_pk"] = a.public_key
    if a.contribute:                        # this computer's contributor account goes onto the device
        acct = _load_account()
        if not contrib.clean_name(acct.get("name")):
            sys.exit('--contribute: your account has no anonymous ID yet. Pick one: spy account --name "ID"')
        out.update(contrib_seed=acct["seed"], contrib_name=acct.get("name") or "", contrib_listed=bool(acct.get("listed", True)))
    elif a.contribute is False:
        out["contrib_seed"] = ""
    if a.no_upload_networks: out["upload_networks"] = []
    if a.upload_network:
        if len(a.upload_network) > 3: sys.exit("at most 3 --upload-network")
        if len(set(a.upload_network)) < len(a.upload_network): sys.exit("an --upload-network is listed twice")
        out["upload_networks"] = [_net(ss, getpass.getpass(f"Password for {ss} (Enter = open network, or keep saved): "))
                                  for ss in a.upload_network]
    for flag, key in ((a.alert_off, "alert"), (a.log_off, "log")):
        if flag:
            out[key] = [c.upper() for c in flag.split(",")]     # applied against current below
    return out


def _mac(m):
    import re
    m = m.strip().lower().replace("-", ":")
    if not re.fullmatch(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}", m):
        sys.exit(f"{m!r} is not a MAC address (aa:bb:cc:dd:ee:ff)")
    return m


def _ignore_list(a, current):
    """--ignore adds to the device's list, --unignore removes; None = neither flag given."""
    if not a.ignore and not a.unignore:
        return None
    off = {_mac(m) for m in a.unignore or []}
    out = [m for m in current if m not in off]
    out += [m for m in dict.fromkeys(_mac(m) for m in a.ignore or []) if m not in out]
    if len(out) > 16:
        sys.exit("the ignore list holds 16 devices: --unignore one first")
    return out


def _interactive(cur, has):
    import getpass
    print("Press Enter to keep the value in [brackets].\n")
    out = {}
    while True:
        name = _ask("Device name (letters, numbers, - _)", cur.get("name") or "det-01")
        if all(c.isalnum() or c in "-_" for c in name) and 0 < len(name) <= 24: break
        print("  use 1-24 letters, numbers, - or _")
    out["name"] = name
    out["volume"] = int(_ask("Volume 0-10 (0 = silent)", cur.get("volume", 6)))
    if has.get("rayhunter"):
        out["rayhunter_ssid"] = _ask("Rayhunter hotspot Wi-Fi name", cur.get("rayhunter_ssid", ""))
        pw = getpass.getpass("Rayhunter hotspot Wi-Fi password" + (" (Enter = keep saved)" if cur.get("rayhunter_pass_set") else "") + ": ")
        if pw: out["rayhunter_pass"] = pw
        nets = _ask_networks(cur)
        if nets is not None: out["upload_networks"] = nets
        pk = _ask("Your upload public key (from spy keygen; Enter to skip)", cur.get("recipient_pk", ""))
        if pk: out["recipient_pk"] = pk
    return out


def cmd_setup(a):
    if a.make_sd_file:                      # no device needed: write config.json for the SD card
        out = {k: v for k, v in _settings_from_args(a, {}).items() if not k.endswith("_off")}
        if _ignore_list(a, []) is not None: out["ignore"] = _ignore_list(a, [])
        if "log" in out or "alert" in out:
            for k in ("log", "alert"):
                if k in out:
                    base = [c for c in ssdf.CATEGORIES if c not in ("STATUS", "HACKING_GEAR", "FLEET")]   # firmware defaults
                    out[k] = [c for c in base if c not in out[k]]
        Path(a.make_sd_file).write_text(json.dumps(out, indent=2))
        print(f"wrote {a.make_sd_file}: copy it to the root of the SD card and switch the device on.")
        return
    if not a.port:
        sys.exit("--port is required (COM5, /dev/ttyACM0...), or use --make-sd-file")
    d = DeviceLink(a.port)
    hello = d.send({"cmd": "hello"})
    if hello.get("board") == "bridge":
        sys.exit(hello.get("message"))
    print(f"Spy Spotter {hello['tier']} (firmware {hello['firmware']}){'' if hello.get('configured') else ', not set up yet'}")
    if a.reset:
        d.send({"cmd": "reset"}); print("settings cleared"); return
    if a.test:
        d.send({"cmd": "test", "category": "FLOCK"}); print("played a test alert"); return
    if a.locate is not None:
        r = d.send({"cmd": "locate", "on": a.locate})
        if not r.get("ok"):
            sys.exit(f"locate: {r.get('error', 'this firmware has no locate mode (needs 0.6.0)')}")
        print("locate mode on: it ticks faster as the signal gets stronger, and stops after 2 minutes"
              if r.get("locating") else "locate mode off")
        return
    if a.baseline is not None:
        r = d.send({"cmd": "baseline", "on": a.baseline})
        if not r.get("ok"):
            sys.exit(f"baseline: {r.get('error', 'this firmware has no baseline mode (needs 0.7.0)')}")
        print("baseline mode on: learning what is here for 3 minutes, then it reports new devices"
              if r.get("baseline") != "off" else "baseline mode off")
        return
    cur = d.send({"cmd": "get"})["settings"]
    if a.status:
        if hello.get("pubkey"):
            import seclog
            print(f"log signing key: {hello['pubkey']}  (fingerprint {seclog.fingerprint(hello['pubkey'])})")
        print(json.dumps(d.send({"cmd": "status"}), indent=2)); return
    if a.show:
        print(json.dumps(cur, indent=2)); return
    if a.file:
        new = json.loads(Path(a.file).read_text())
    else:
        new = _settings_from_args(a, hello["has"])
        ign = _ignore_list(a, cur.get("ignore", []))
        if ign is not None: new["ignore"] = ign
        if "upload_networks" in new and not hello["has"].get("bridge"):
            sys.exit(f"the {hello['tier']} doesn't upload (Pro and Sweep do): pull its log over USB or from the SD card")
        if new.get("contrib_seed") and not hello["has"].get("upload"):
            sys.exit(f"this {hello['tier']} (firmware {hello['firmware']}) can't send finds by itself: a Pro or Sweep with "
                     "firmware 0.12.0 can. Send its log with: spy upload FILE (or the viewer page, for a Dongle)")
        if "log" in new or "alert" in new:  # --alert-off/--log-off name categories to switch off
            for k in ("log", "alert"):
                if k in new:
                    off = set(new[k]); new[k] = [c for c in cur[k] if c not in off]
        if not new:
            new = _interactive(cur, hello["has"])
    r = d.send({"cmd": "set", "settings": new})
    if not r.get("ok"):
        sys.exit(f"not saved: {r.get('error')}")
    print("saved." + (" The bridge board gets its settings over the internal link." if hello["has"].get("bridge") else ""))
    now = r.get("settings") or {}
    if "contrib_seed" in new:
        if now.get("contrib_set"):
            print(f"Contributing as account {now.get('contrib_id', '?')}: fixed-camera finds with a position are sent to the "
                  "project when an upload network is in range." + ("" if now.get("upload_networks") else
                  "\n  ! no upload network is set yet: add one with --upload-network SSID"))
        else:
            print("Not contributing from this device any more; finds waiting on its SD card were deleted.")


# ======================================================================== live
def _forwarders(a):
    fw = []
    if a.ntfy:
        import requests
        def ntfy(r):
            body = f"{ssdf.title(r)} ({r['category']})"
            if ssdf.rssi(r) is not None: body += f", {ssdf.rssi(r)} dBm"
            if a.share_location and ssdf.latlon(r): body += " at %.5f,%.5f" % ssdf.latlon(r)
            hi = r["category"] in ("CELL_SITE_SIMULATOR", "TRACKER", "DEAUTH")
            requests.post(a.ntfy, data=body.encode(), timeout=10,
                          headers={"Title": "Spy Spotter", "Tags": "eyes," + r["category"].lower(),
                                   "Priority": "high" if hi else "default"})
        fw.append(ntfy)
    if a.webhook:
        import requests
        fw.append(lambda r: requests.post(a.webhook, json=_shareable(r, a), timeout=10))
    if a.mqtt:
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            sys.exit("pip install paho-mqtt")
        host, _, port = a.mqtt.partition(":")
        cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="spy-spotter")
        if a.mqtt_user: cli.username_pw_set(a.mqtt_user, os.environ.get("MQTT_PASSWORD"))
        cli.connect(host, int(port or 1883)); cli.loop_start()
        announced = set()
        def mqtt_pub(r):
            dev = r["device"]["id"]; base = f"spyspotter/{dev}"
            if a.homeassistant and dev not in announced:      # Home Assistant MQTT discovery
                info = {"identifiers": [f"spyspotter_{dev}"], "name": f"Spy Spotter {dev}",
                        "manufacturer": "Spy Spotter (DIY)", "sw_version": r["device"].get("firmware")}
                cli.publish(f"homeassistant/sensor/spyspotter_{dev}/last/config", json.dumps({
                    "name": "Last detection", "unique_id": f"spyspotter_{dev}_last", "state_topic": f"{base}/last",
                    "value_template": "{{ value_json.label }}", "json_attributes_topic": f"{base}/last",
                    "icon": "mdi:cctv", "device": info}), retain=True)
                cli.publish(f"homeassistant/binary_sensor/spyspotter_{dev}/alert/config", json.dumps({
                    "name": "Alert", "unique_id": f"spyspotter_{dev}_alert", "state_topic": f"{base}/alert",
                    "off_delay": 60, "device_class": "safety", "device": info}), retain=True)
                announced.add(dev)
            msg = _shareable(r, a)
            cli.publish(f"{base}/detection", json.dumps(msg))
            cli.publish(f"{base}/last", json.dumps({"label": ssdf.title(r), **msg}), retain=True)
            cli.publish(f"{base}/alert", "ON")
        fw.append(mqtt_pub)
    return fw


def _shareable(r, a):
    """What leaves the laptop on live forwarding: no MAC/SSID/name, location only if asked."""
    out = {k: v for k, v in r.items() if k not in ("target", "location")}
    if a.share_location: out["location"] = r.get("location")
    if a.share_identifiers: out["target"] = r.get("target")
    return out


def cmd_live(a):
    fw = _forwarders(a)
    con = db() if a.store else None
    log = open(a.log, "a", encoding="utf-8") if a.log else None
    src = _serial(a.port) if a.port else sys.stdin
    print(f"listening on {a.port or 'stdin'}; forwarding to {len(fw)} target(s). Ctrl+C to stop.", file=sys.stderr)
    try:
        while True:
            raw = src.readline()
            if isinstance(raw, bytes): raw = raw.decode("utf-8", "replace")
            if not raw:
                if src is sys.stdin: break
                continue
            line = raw.strip()
            if not line.startswith("{"):
                if line.startswith("#"): print(line, file=sys.stderr)
                continue
            try:
                r = ssdf.normalize(json.loads(line))
            except (json.JSONDecodeError, ssdf.Invalid):
                continue
            if log: log.write(line + "\n"); log.flush()
            if con: store(con, r); con.commit()
            tier = (r.get("confidence") or {}).get("tier")
            print(f"{r.get('time') or '-':20} {r['category']:20} {ssdf.title(r)}  {ssdf.rssi(r) or ''}")
            if not ssdf.is_detection(r) or (tier == "weak" and not a.all) or (r["category"] == "DEVICE" and not a.all):
                continue
            if a.only and r["category"] not in a.only.upper().split(","):
                continue
            for f in fw:
                try: f(r)
                except Exception as e: print(f"  ! forward failed: {e.__class__.__name__}: {e}", file=sys.stderr)
    except KeyboardInterrupt:
        pass


# ======================================================================== main
def main():
    p = argparse.ArgumentParser(prog="spy", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    fmts = ",".join(exporters.PRIVATE_FORMATS)

    k = sub.add_parser("keygen", help="make the X25519 key pair"); k.add_argument("--force", action="store_true")
    k.set_defaults(f=cmd_keygen)
    pl = sub.add_parser("pull", help="fetch + decrypt batches from the VPS")
    pl.add_argument("--from-dir", help="read .bin batches from a folder instead")
    pl.add_argument("--recheck", action="store_true")
    pl.add_argument("--contrib", action="store_true", help="contributors' signed batches (/dav/contrib-admin/)")
    pl.set_defaults(f=cmd_pull)
    ac = sub.add_parser("account", help="your anonymous contributor account")
    ac.add_argument("--new", action="store_true", help="make one (no e-mail, no password)")
    ac.add_argument("--name", help="your anonymous ID (needed with --new): a name only you use, 3-24 characters")
    ac.add_argument("--listed", action="store_true", help="show me on the leaderboard (default)")
    ac.add_argument("--unlisted", action="store_true", help="count my finds, but don't show my name")
    ac.add_argument("--export", metavar="FILE", help="write a backup of the account file")
    ac.add_argument("--restore", metavar="FILE", help="use an account file (backup, or saved from the upload page)")
    ac.add_argument("--force", action="store_true"); ac.set_defaults(f=cmd_account)
    up = sub.add_parser("upload", help="send fixed-camera detections to the project (sealed + signed)")
    up.add_argument("files", nargs="+"); up.add_argument("--url", default=contrib.UPLOAD_URL)
    up.add_argument("--public-key", help="project key (default: tools/upload/project.json)")
    up.add_argument("--save-dir", help="write the sealed batches here instead of uploading")
    up.set_defaults(f=cmd_upload)
    lb = sub.add_parser("leaderboard", help="contributor ranking (credits confirmed sites to the first finder)")
    lb.add_argument("--sites", help="the reviewed, published cameras.geojson")
    lb.add_argument("--out", default="leaderboard.json")
    lb.add_argument("--radius", type=float, default=150, help="meters from a site that count as evidence")
    lb.add_argument("--hide", action="append", metavar="ACCOUNT", help="keep an account off the board (abuse)")
    lb.add_argument("--unhide", action="append", metavar="ACCOUNT")
    lb.add_argument("--accounts", action="store_true", help="list contributor accounts and stop")
    lb.set_defaults(f=cmd_leaderboard)
    im = sub.add_parser("import", help="add .jsonl files to the database"); im.add_argument("files", nargs="+")
    im.set_defaults(f=cmd_import)
    d = sub.add_parser("dump", help="read a Mini's or Dongle's flash log over USB")
    d.add_argument("--port", required=True, help="COM5, /dev/ttyACM0, ...")
    d.add_argument("-o", "--out", default="dump.jsonl")
    d.add_argument("--timeout", type=float, default=10, help="seconds with no data before giving up (default 10)")
    d.add_argument("--import", dest="import_", action="store_true", help="also add it to the database")
    d.set_defaults(f=cmd_dump)

    v = sub.add_parser("validate", help="check files against the SSDF schema"); v.add_argument("files", nargs="+")
    v.add_argument("--max-errors", type=int, default=20); v.set_defaults(f=cmd_validate)
    sk_ = sub.add_parser("sigkey", help="maintainers: the key that signs signature updates")
    sk_.add_argument("--new", action="store_true", help="make the signing key (once, ever)")
    sk_.add_argument("--pin", action="store_true", help="write its public half into firmware/lib/signatures/sigkey.h")
    sk_.add_argument("--force", action="store_true"); sk_.set_defaults(f=cmd_sigkey)
    sg = sub.add_parser("sigs", help="signature updates without reflashing (signatures.bin)")
    sg.add_argument("--build", metavar="FILE", help="maintainers: sign firmware/signatures/signatures.json into FILE")
    sg.add_argument("--version", type=int, help="with --build: table version (default: firmware/signatures/VERSION)")
    sg.add_argument("--info", metavar="FILE", help="what is in a signatures.bin, and is its signature the project's")
    sg.add_argument("--port", help="the scanner board's port: shows the signatures the device uses")
    sg.add_argument("--send", metavar="FILE", help="with --port: send a signatures.bin to the device")
    sg.add_argument("--remove", action="store_true", help="with --port: go back to the built-in signatures")
    sg.set_defaults(f=cmd_sigs)
    vf = sub.add_parser("verify", help="check a log's hash chain and signed anchors (firmware 0.7.0+)")
    vf.add_argument("files", nargs="+"); vf.add_argument("--key", help="the device's public key (base64), to insist on it")
    vf.set_defaults(f=cmd_verify)
    op = sub.add_parser("open", help="decrypt a sealed log with your private key")
    op.add_argument("files", nargs="+"); op.add_argument("-o", "--out", default="opened.jsonl"); op.set_defaults(f=cmd_open)
    c = sub.add_parser("convert", help="convert .jsonl files to other formats")
    c.add_argument("files", nargs="+"); c.add_argument("--to", required=True, help=f"one or more of {fmts}")
    c.add_argument("-o", "--out"); c.add_argument("--include-status", action="store_true")
    c.add_argument("--vendors", action="store_true", help="add IEEE vendor names (needs spy oui --update once)")
    c.add_argument("--db", help=argparse.SUPPRESS)
    c.set_defaults(f=cmd_convert)
    vd = sub.add_parser("vendors", help="who registered each MAC block (offline IEEE lookup)")
    vd.add_argument("files", nargs="+"); vd.add_argument("-o", "--out", help="also write the tagged records (.jsonl)")
    vd.add_argument("--db", help="vendor database (default ~/.spyspotter/oui.tsv)"); vd.set_defaults(f=cmd_vendors)
    ou = sub.add_parser("oui", help="get / inspect the IEEE vendor database; look up MACs")
    ou.add_argument("macs", nargs="*", help="addresses to look up")
    ou.add_argument("--update", action="store_true", help="download the IEEE MA-L/MA-M/MA-S/IAB listings")
    ou.add_argument("--from", dest="from_dir", metavar="DIR", help="build from oui.csv, mam.csv, oui36.csv, iab.csv in DIR")
    ou.add_argument("--fetched", metavar="YYYY-MM-DD", help="with --from: when you downloaded them (default today)")
    ou.add_argument("--db", help=argparse.SUPPRESS); ou.set_defaults(f=cmd_oui)
    e = sub.add_parser("export", help="whole database -> private formats")
    e.add_argument("--out", default="export"); e.add_argument("--formats", default="jsonl,csv,geojson,kml,gpx")
    e.set_defaults(f=cmd_export)

    for name, fn, default_out, helptext in (("export-public", cmd_export_public, "cameras.geojson", "publishable GeoJSON"),
                                            ("export-osm", cmd_export_osm, "deflock-candidates.osm", "JOSM file for DeFlock")):
        ep = sub.add_parser(name, help=helptext)
        ep.add_argument("files", nargs="*", help="read these instead of the database")
        ep.add_argument("--out", default=default_out)
        ep.add_argument("--radius", type=float, default=100, help="cluster radius in meters")
        ep.add_argument("--min-hits", type=int, default=2, help="detections needed unless seen on 2+ days")
        ep.add_argument("--exclude", action="append", metavar="LAT,LON,RADIUS_M", help="drop a zone; repeatable")
        ep.add_argument("--categories", default=",".join(sorted(ssdf.PUBLIC_DEFAULT)),
                        help=f"from {sorted(ssdf.PUBLIC_ALLOWED)}")
        if name == "export-public":
            ep.add_argument("--with-counts", action="store_true", help="add days_observed (reveals routine)")
        else:
            ep.add_argument("--skip-mapped", action="store_true", help="leave out sites OSM already has (spy osm-fetch)")
            ep.add_argument("--within", type=float, default=50, help="meters from an OSM node that count as mapped")
        ep.set_defaults(f=fn)

    of = sub.add_parser("osm-fetch", help="cache the ALPRs and gunshot detectors OpenStreetMap already has")
    of.add_argument("--bbox", metavar="WEST,SOUTH,EAST,NORTH", help="ask Overpass for this box (the box is sent)")
    of.add_argument("--from", dest="from_file", metavar="FILE", help="read Overpass JSON or GeoJSON instead (offline)")
    of.set_defaults(f=cmd_osm_fetch)
    oo = sub.add_parser("osm-overlay", help="rebuild the community map's OpenStreetMap layer (tools/map/mapped.json)")
    oo.add_argument("--from", dest="from_file", help="Overpass JSON or GeoJSON you already have, instead of asking Overpass")
    oo.add_argument("--out", default=str(Path(__file__).resolve().parent / "map" / "mapped.json"))
    oo.set_defaults(f=cmd_osm_overlay)
    si = sub.add_parser("sites", help="build sites.bin for the SD card (known-camera proximity alerts)")
    si.add_argument("--from", dest="from_", metavar="GEOJSON", action="append", help="cameras.geojson; repeatable")
    si.add_argument("--osm", action="store_true", help="include the OSM nodes from spy osm-fetch")
    si.add_argument("--within", type=float, default=50, help="drop your own site when OSM has one this close")
    si.add_argument("-o", "--out", default="sites.bin"); si.set_defaults(f=cmd_sites)
    lo = sub.add_parser("pinpoint", help="estimate each fixed camera's spot from signal strength along your track")
    lo.add_argument("files", nargs="*", help="read these instead of the database")
    lo.add_argument("-o", "--out", help="also write a PRIVATE GeoJSON of the estimates")
    lo.add_argument("--categories", default="FLOCK,ALPR", help=f"from {sorted(ssdf.PUBLIC_ALLOWED)}")
    lo.add_argument("--n", type=float, default=2.7, help="path-loss exponent: 2 open road, 3-4 built-up")
    lo.add_argument("--min-samples", type=int, default=4, help="sightings a device needs to be located")
    lo.add_argument("--max-acc", type=float, default=30, help="ignore fixes less accurate than this (m)")
    lo.set_defaults(f=cmd_pinpoint)
    for name, fn, default_out, helptext in (("report", cmd_report, "report.html", "one-page summary of a trip or sweep"),
                                            ("request", cmd_request, "request.md", "draft a public-records request for a site")):
        rp = sub.add_parser(name, help=helptext)
        rp.add_argument("files", nargs="*", help="read these instead of the database")
        rp.add_argument("--out", default=default_out)
        rp.add_argument("--radius", type=float, default=100, help="meters that group detections into one site")
        rp.add_argument("--min-hits", type=int, default=1, help="detections a site needs unless seen on 2+ days")
        if name == "report":
            rp.add_argument("--title", default="Spy Spotter report")
            rp.add_argument("--redact", action="store_true", help="no route, no identifiers, rounded positions, months")
            rp.add_argument("--pdf", metavar="FILE", help="also write a PDF (needs playwright)")
        else:
            rp.add_argument("--site", type=int, help="site number from the list (same numbers as spy report)")
            rp.add_argument("--agency", help="who you think operates it")
            rp.add_argument("--state", help="two-letter state with its own template (ct); otherwise generic")
            rp.add_argument("--requester", help="your name and contact details for the signature")
        rp.set_defaults(f=fn)

    st = sub.add_parser("setup", help="set up a device over USB (or write an SD-card config.json)")
    st.add_argument("--port", help="the scanner board's port: COM5, /dev/ttyACM0, ...")
    st.add_argument("--name"); st.add_argument("--volume", type=int); st.add_argument("--brightness", type=int)
    st.add_argument("--silent", action=argparse.BooleanOptionalAction, help="silent mode: no sound, lights still work")
    st.add_argument("--leds", action=argparse.BooleanOptionalAction, help="--no-leds turns the lights off")
    st.add_argument("--screen", action=argparse.BooleanOptionalAction, help="--no-screen turns the display off")
    st.add_argument("--vibrate", action=argparse.BooleanOptionalAction, help="pulse a vibration motor fitted in place of the buzzer")
    st.add_argument("--sites", action=argparse.BooleanOptionalAction, help="--no-sites: no alerts near known cameras (sites.bin)")
    st.add_argument("--samples", action=argparse.BooleanOptionalAction,
                    help="position samples of fixed cameras while moving, for spy pinpoint (firmware 0.13.0+)")
    st.add_argument("--site-radius", type=int, metavar="METERS", help="how close a known camera alerts (50-1000)")
    st.add_argument("--ignore", metavar="MAC", action="append", help="never log or alert this device; repeatable (adds to the list)")
    st.add_argument("--unignore", metavar="MAC", action="append", help="take a device off the ignore list; repeatable")
    st.add_argument("--locate", action=argparse.BooleanOptionalAction, help="start / stop locate mode on the last device that alerted")
    st.add_argument("--baseline", action=argparse.BooleanOptionalAction, help="start / stop baseline mode (room check: reports new devices)")
    st.add_argument("--seal-log", action=argparse.BooleanOptionalAction, help="encrypt the log file to your public key (needs --public-key once)")
    st.add_argument("--gps-baud", type=int, choices=[0, 4800, 9600, 19200, 38400, 57600, 115200],
                    help="GPS module speed; 0 = firmware default")
    st.add_argument("--rayhunter-ssid"); st.add_argument("--rayhunter-pass", action="store_true", help="ask for it")
    st.add_argument("--public-key", help="base64 key from spy keygen")
    st.add_argument("--upload-network", metavar="SSID", action="append",
                    help="Wi-Fi to upload over when in range (asks for its password); repeat for up to 3, in order. "
                         "Replaces the saved list")
    st.add_argument("--no-upload-networks", action="store_true", help="forget all upload networks")
    st.add_argument("--contribute", action=argparse.BooleanOptionalAction,
                    help="Pro, Sweep: put your contributor account (spy account) on the device, so it sends its "
                         "fixed-camera finds to the project by itself; --no-contribute takes it off again")
    st.add_argument("--alert-off", metavar="CATS", help="comma list: no beep for these (still logged)")
    st.add_argument("--log-off", metavar="CATS", help="comma list: don't log these at all")
    st.add_argument("--file", help="apply settings from a JSON file (same keys as config.json)")
    st.add_argument("--show", action="store_true"); st.add_argument("--status", action="store_true")
    st.add_argument("--test", action="store_true", help="play a test alert"); st.add_argument("--reset", action="store_true")
    st.add_argument("--make-sd-file", metavar="PATH", help="write config.json for the SD card instead")
    st.set_defaults(f=cmd_setup)

    lv = sub.add_parser("live", help="watch the device and forward alerts")
    lv.add_argument("--port", help="serial port; omit to read stdin")
    lv.add_argument("--ntfy", metavar="URL", help="ntfy topic URL, e.g. https://ntfy.sh/your-secret-topic")
    lv.add_argument("--webhook", metavar="URL", help="POST each detection as JSON")
    lv.add_argument("--mqtt", metavar="HOST[:PORT]"); lv.add_argument("--mqtt-user")
    lv.add_argument("--homeassistant", action="store_true", help="publish Home Assistant discovery configs")
    lv.add_argument("--only", help="comma list of categories to forward")
    lv.add_argument("--all", action="store_true", help="forward weak hits and DEVICE records (every other device) too")
    lv.add_argument("--share-location", action="store_true", help="include GPS in forwarded alerts")
    lv.add_argument("--share-identifiers", action="store_true", help="include MAC/SSID/name in forwarded alerts")
    lv.add_argument("--log", help="append raw lines to this .jsonl"); lv.add_argument("--store", action="store_true",
                                                                                      help="also save to the database")
    lv.set_defaults(f=cmd_live)

    a = p.parse_args(); a.f(a)


if __name__ == "__main__":
    main()
