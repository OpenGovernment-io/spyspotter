"""
contrib.py - anonymous contributor accounts, signed upload batches and the contributor leaderboard.

No server code (CLAUDE.md rule 7): an account is an Ed25519 key pair made on the contributor's computer (or
in the upload page, tools/upload/). There is no sign-up, e-mail or password: the account id is a hash of the
public key, and whoever holds the key file is the account. Each upload is

    sealed_box(project_pk,  b"SSU1" | account_pk (32) | ed25519_sig(b"SSU1" | payload) (64) | payload)

with payload = UTF-8 JSON {"v": 1, "name": str|null, "listed": bool, "client": str, "records": [SSDF 1.x, ...]}.
The server stores ciphertext under a random name (PUT only, see server/contrib_setup.sh). Only the project's
offline private key opens a batch; the signature then proves which account sent it, so nobody can upload in
someone else's name. Records are namespaced by account in the database, so two contributors' "det-01" don't
collide. tools/upload/crypto.js builds the same bytes in the browser (tools/tests/upload_crypto.mjs checks it).

Leaderboard (docs/CONTRIBUTE.md): one point per *confirmed* site (a point in the reviewed, published
cameras.geojson) to the contributor whose evidence of it reached the server first. "First" is the server's
receive time, not the record's own clock, so back-dated uploads can't steal a find; the project's own
devices compete by record time and earn no points. Only names and counts are published: no areas, no
routes, no dates finer than the month the board was made.
"""
import base64
import hashlib
import json
import re
import secrets
import time
from pathlib import Path

import ssdf

MAGIC = b"SSU1"
BATCH_RECORDS = 2000            # ~1 MB of SSDF per batch; Caddy caps uploads at 2 MB
UPLOAD_URL = "https://opengovernment.io/surveillance/dav/contrib/"
PROJECT_JSON = Path(__file__).resolve().parent / "upload" / "project.json"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{1,22}[A-Za-z0-9]$")
BATCH_NAME_RE = re.compile(r"^[0-9a-f]{32}\.bin$")


class BadBatch(ValueError):
    pass


# ======================================================================== accounts
def account_id(pk: bytes) -> str:
    """16 characters, lowercase base32 of the first 10 bytes of sha256(public key)."""
    return base64.b32encode(hashlib.sha256(pk).digest()[:10]).decode().lower()


def clean_name(name):
    """A display name (the contributor's anonymous ID), or None. 3-24 letters, digits, space, _ . - ; no
    leading/trailing punctuation; "anon" is what no ID looks like, so it isn't one."""
    if name is None:
        return None
    name = " ".join(str(name).split())
    return name if NAME_RE.match(name) and name.lower() != "anon" else None


def display(acct, name):
    """What the leaderboard shows: the chosen name (or anon) plus a short id tag, so names can't be impersonated."""
    return f"{name or 'anon'} #{acct[:4]}"


def new_account(name=None, listed=True):
    if name is not None and clean_name(name) is None:
        raise ValueError("name: 3-24 letters, digits, spaces, _ . - (start and end with a letter or digit)")
    return {"spy_account": 1, "seed": base64.b64encode(secrets.token_bytes(32)).decode(),
            "name": clean_name(name), "listed": bool(listed)}


def check_account(acct):
    # "snoop_account" is the same file from before the rename to Spy Spotter: the key is the account, keep it working
    if not isinstance(acct, dict) or 1 not in (acct.get("spy_account"), acct.get("snoop_account")):
        raise ValueError("not a Spy Spotter account file")
    seed = base64.b64decode(acct.get("seed", ""))
    if len(seed) != 32:
        raise ValueError("account file: bad key")
    return acct


def signing_key(acct):
    from nacl.signing import SigningKey
    return SigningKey(base64.b64decode(check_account(acct)["seed"]))


def public_key(acct) -> bytes:
    return bytes(signing_key(acct).verify_key)


# ======================================================================== records
def public_only(recs):
    """What a contributor uploads: fixed infrastructure with a position. Trackers, phones, glasses, radios,
    Rayhunter and sensor readings never leave the contributor's computer."""
    # samples (SSDF 1.6) are a dense trace of the contributor's route past a camera: they stay home too
    keep = [r for r in recs if r.get("category") in ssdf.PUBLIC_ALLOWED and ssdf.latlon(r) and not ssdf.is_sample(r)]
    # chain (SSDF 1.2) is a hash of the record logged just before, which may be a private one: it stays home
    keep = [{k: v for k, v in r.items() if k != "chain"} for r in keep]
    return keep, len(recs) - len(keep)


# ======================================================================== batches
def make_batch(records, acct, project_pk: bytes, client="spy") -> bytes:
    from nacl.public import PublicKey, SealedBox
    sk = signing_key(acct)
    payload = json.dumps({"v": 1, "name": acct.get("name"), "listed": bool(acct.get("listed", True)),
                          "client": client, "records": records}, separators=(",", ":")).encode()
    sig = sk.sign(MAGIC + payload).signature
    return SealedBox(PublicKey(project_pk)).encrypt(MAGIC + bytes(sk.verify_key) + sig + payload)


def open_batch(blob: bytes, private_key: bytes):
    """-> (account_id, public key b64, payload dict). Raises BadBatch on anything wrong."""
    from nacl.exceptions import BadSignatureError, CryptoError
    from nacl.public import PrivateKey, SealedBox
    from nacl.signing import VerifyKey
    try:
        plain = SealedBox(PrivateKey(private_key)).decrypt(blob)
    except CryptoError:
        raise BadBatch("cannot decrypt (wrong key or damaged upload)")
    if len(plain) < 4 + 32 + 64 or plain[:4] != MAGIC:
        raise BadBatch("not a contributor batch")
    pk, sig, payload = plain[4:36], plain[36:100], plain[100:]
    try:
        VerifyKey(pk).verify(MAGIC + payload, sig)
    except BadSignatureError:
        raise BadBatch("bad signature")
    try:
        meta = json.loads(payload.decode("utf-8"))
    except ValueError:
        raise BadBatch("payload is not JSON")
    if not isinstance(meta, dict) or meta.get("v") != 1 or not isinstance(meta.get("records"), list):
        raise BadBatch("unknown payload version")
    return account_id(pk), base64.b64encode(pk).decode(), meta


def batch_name():
    return secrets.token_hex(16) + ".bin"


def chunks(recs, n=BATCH_RECORDS):
    for i in range(0, len(recs), n):
        yield recs[i:i + n]


def project_key(override=None) -> bytes:
    """The project's upload public key: --public-key, else tools/upload/project.json (pinned in the repo)."""
    b64 = override
    if not b64 and PROJECT_JSON.exists():
        b64 = json.loads(PROJECT_JSON.read_text()).get("public_key")
    if not b64:
        raise ValueError(f"no project public key: set public_key in {PROJECT_JSON} (from spy keygen) "
                         "or pass --public-key")
    pk = base64.b64decode(b64)
    if len(pk) != 32:
        raise ValueError("project public key must be 32 bytes (base64)")
    return pk


# ======================================================================== database (spy.py's sqlite)
def init_db(con):
    con.execute("""CREATE TABLE IF NOT EXISTS accounts (
        id TEXT PRIMARY KEY, pk TEXT, name TEXT, listed INTEGER, first_received TEXT, last_received TEXT,
        hidden INTEGER DEFAULT 0)""")
    con.execute("""CREATE TABLE IF NOT EXISTS credits (
        dev TEXT, seq INTEGER, account TEXT, received TEXT, PRIMARY KEY (dev, seq))""")


def iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def store_batch(con, acct, pk_b64, meta, received: str):
    """Add one opened batch. Returns (stored, dropped). Non-public or broken records are dropped here too,
    in case a modified client sent them."""
    init_db(con)
    row = con.execute("SELECT last_received FROM accounts WHERE id=?", (acct,)).fetchone()
    name, listed = clean_name(meta.get("name")), 1 if meta.get("listed", True) else 0
    if row is None:
        con.execute("INSERT INTO accounts (id, pk, name, listed, first_received, last_received) VALUES (?,?,?,?,?,?)",
                    (acct, pk_b64, name, listed, received, received))
    else:
        con.execute("UPDATE accounts SET first_received=MIN(first_received, ?) WHERE id=?", (received, acct))
        if received >= (row[0] or ""):                    # newest batch sets the name and listing choice
            con.execute("UPDATE accounts SET name=?, listed=?, last_received=? WHERE id=?", (name, listed, received, acct))
    stored = dropped = 0
    for raw in meta["records"]:
        try:
            r = ssdf.normalize(raw)
        except Exception:
            dropped += 1; continue
        if r["category"] not in ssdf.PUBLIC_ALLOWED or not ssdf.latlon(r) or ssdf.is_sample(r):
            dropped += 1; continue
        dev = f"{acct}/{r['device']['id']}"
        ll = ssdf.latlon(r)
        cur = con.execute("INSERT OR IGNORE INTO records VALUES (?,?,?,?,?,?,?,?)",
                          (dev, int(r["seq"]), r.get("time"), ll[0], ll[1], r["sensor"], r["category"],
                           json.dumps(r, separators=(",", ":"))))
        if cur.rowcount:
            con.execute("INSERT OR IGNORE INTO credits VALUES (?,?,?,?)", (dev, int(r["seq"]), acct, received))
            stored += 1
        else:                                             # same record sent again: keep the earliest receipt
            con.execute("UPDATE credits SET received=MIN(received, ?) WHERE dev=? AND seq=?", (received, dev, int(r["seq"])))
    return stored, dropped


# ======================================================================== leaderboard
def load_sites(path):
    """Confirmed sites: the reviewed GeoJSON you publish (spy export-public output after checking it)."""
    fc = json.loads(Path(path).read_text())
    out = []
    for f in fc.get("features", []):
        lon, lat = f["geometry"]["coordinates"][:2]
        cat = (f.get("properties") or {}).get("category")
        if cat in ssdf.PUBLIC_ALLOWED:
            out.append((float(lat), float(lon), cat))
    return out


def leaderboard(con, sites, radius=150.0, hide=(), month=None):
    from exporters import haversine_m
    init_db(con)
    rows = con.execute(f"""SELECT r.lat, r.lon, r.category, r.time, c.account, c.received
        FROM records r LEFT JOIN credits c ON r.dev = c.dev AND r.seq = c.seq
        WHERE r.lat IS NOT NULL AND r.category IN ({",".join("?" * len(ssdf.PUBLIC_ALLOWED))})""",
                       sorted(ssdf.PUBLIC_ALLOWED)).fetchall()
    finds = {}
    for lat, lon, cat in sites:
        best = None
        for rlat, rlon, rcat, rtime, acct, received in rows:
            when = received if acct else rtime              # contributors: server receive time; project: record time
            if rcat != cat or not when or haversine_m((lat, lon), (rlat, rlon)) > radius:
                continue
            if best is None or (when, acct or "") < best:
                best = (when, acct or "")
        if best and best[1]:
            finds[best[1]] = finds.get(best[1], 0) + 1
    accts = {a: (n, l, h) for a, n, l, h in con.execute("SELECT id, name, listed, hidden FROM accounts")}
    # Anonymous IDs are unique: when two accounts use the same one (any case), the account that reached the
    # server first keeps it and the others show as anon (their tag still tells them apart).
    owner = {}
    for a, n, first in con.execute("SELECT id, name, first_received FROM accounts WHERE name IS NOT NULL ORDER BY first_received, id"):
        owner.setdefault(n.lower(), a)
    accts = {a: (n if n and owner.get(n.lower()) == a else None, l, h) for a, (n, l, h) in accts.items()}
    hide = set(hide)
    shown, others = [], 0
    for a, n in finds.items():
        name, listed, hidden = accts.get(a, (None, 1, 0))
        if listed and not hidden and a not in hide:
            shown.append((n, a, name))
        else:
            others += n
    shown.sort(key=lambda x: (-x[0], x[1]))
    entries, prev, rank = [], None, 0
    for i, (n, a, name) in enumerate(shown, 1):
        if n != prev:
            rank, prev = i, n
        entries.append({"rank": rank, "name": display(a, name), "finds": n})
    return {"generated": month or time.strftime("%Y-%m", time.gmtime()), "confirmed_sites": len(sites),
            "credited": sum(finds.values()), "unlisted_finds": others, "radius_m": radius, "entries": entries}
