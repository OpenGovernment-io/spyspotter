"""
seclog.py - the two log protections firmware 0.7.0 adds (SSDF 1.2), from the reading side.

Hash chain (tamper evidence). Every record carries chain.prev = base64 SHA-256 of the previous record's line,
exactly as written (no newline). "" marks the first record a device ever chained. Now and then the device
writes an anchor: a STATUS record whose chain also has
    key   base64 Ed25519 public key of the device
    sig   base64 signature of  "SSDF-ANCHOR1|<device.id>|<seq>|<chain.prev>"
Because prev commits to everything before it, a valid anchor vouches for every earlier record in an unbroken
run. What this shows: records were not edited, inserted or removed after the anchor was written, by anyone
without the device's key. What it does not show: that the sensors were right, that nothing was cut off the
end after the last anchor or off the start, or that the key was never copied out of the device's flash.
verify() works on the lines as the device wrote them: a tool that re-serializes records breaks the hashes.

Sealed log (privacy at rest). With seal_log on, the device makes a new X25519 key pair at every boot, writes
    #SEAL1 <base64 ephemeral public key>
and then each record as
    #E <n> <base64 crypto_box(record line)>      nonce = n as 8 bytes little-endian + 16 zero bytes
encrypted to the owner's public key (recipient_pk, from `spy keygen`). The device forgets the ephemeral
secret, so it cannot read its own log back. open_sealed() needs the owner's private key. Lines starting with
'#' are skipped by every SSDF reader, so a sealed file simply looks empty to older tools.
"""
import base64
import hashlib
import json

ANCHOR_TAG = "SSDF-ANCHOR1"


def line_hash(line):
    if isinstance(line, str):
        line = line.encode("utf-8")
    return base64.b64encode(hashlib.sha256(line.rstrip(b"\r\n")).digest()).decode()


def anchor_message(device_id, seq, prev):
    return f"{ANCHOR_TAG}|{device_id}|{seq}|{prev}".encode("utf-8")


def fingerprint(key_b64):
    """Short name for a device key, for comparing by eye with what the device reports."""
    return hashlib.sha256(base64.b64decode(key_b64)).hexdigest()[:16]


# ------------------------------------------------------------------ writing (sample data and tests)
def chain_records(records, signing_key=None, prev="", anchor_labels=("Log anchor",)):
    """Records (dicts, in order, one device) -> lines chained the way the firmware does it. STATUS records
    whose label is in anchor_labels are signed with signing_key (a nacl.signing.SigningKey)."""
    out = []
    for r in records:
        r = dict(r)
        r["chain"] = {"prev": prev}
        if signing_key is not None and r.get("category") == "STATUS" and r.get("label") in anchor_labels:
            sig = signing_key.sign(anchor_message(r["device"]["id"], r["seq"], prev)).signature
            r["chain"]["key"] = base64.b64encode(bytes(signing_key.verify_key)).decode()
            r["chain"]["sig"] = base64.b64encode(sig).decode()
        line = json.dumps(r, separators=(",", ":"), ensure_ascii=False)
        out.append(line)
        prev = line_hash(line)
    return out


def seal_lines(lines, recipient_pk, eph_sk=None, start=0):
    """What the firmware writes with seal_log on. recipient_pk / eph_sk: 32 raw bytes."""
    from nacl.public import Box, PrivateKey, PublicKey
    sk = PrivateKey(eph_sk) if eph_sk else PrivateKey.generate()
    box = Box(sk, PublicKey(recipient_pk))
    out = ["#SEAL1 " + base64.b64encode(bytes(sk.public_key)).decode()]
    for n, line in enumerate(lines, start):
        ct = box.encrypt(line.encode("utf-8"), n.to_bytes(8, "little") + bytes(16)).ciphertext
        out.append(f"#E {n} " + base64.b64encode(ct).decode())
    return out


# ------------------------------------------------------------------ reading
def open_sealed(lines, private_key):
    """-> (plain lines, {"sealed": n, "failed": n, "plain": n}). Lines that were never sealed pass through."""
    from nacl.exceptions import CryptoError
    from nacl.public import Box, PrivateKey, PublicKey
    sk, box, out = PrivateKey(private_key), None, []
    stats = {"sealed": 0, "failed": 0, "plain": 0}
    for raw in lines:
        line = raw.rstrip("\r\n")
        if line.startswith("#SEAL1 "):
            try:
                box = Box(sk, PublicKey(base64.b64decode(line[7:].strip())))
            except Exception:
                box = None
            continue
        if line.startswith("#E "):
            try:
                _, n, b64 = line.split(" ", 2)
                plain = box.decrypt(base64.b64decode(b64), int(n).to_bytes(8, "little") + bytes(16))
                out.append(plain.decode("utf-8")); stats["sealed"] += 1
            except (CryptoError, ValueError, AttributeError, TypeError):
                stats["failed"] += 1
            continue
        if line.strip():
            out.append(line)
            if not line.startswith("#"):
                stats["plain"] += 1
    return out, stats


def verify(lines):
    """Check the hash chain and anchors. -> {device id: report}, report keys:
    records, chained, start ('genesis' | seq it starts at | None), anchored_to (seq | None), anchors,
    after_anchor, keys [base64], problems [str]. ok = no problems."""
    from nacl.exceptions import BadSignatureError
    from nacl.signing import VerifyKey
    devs = {}
    for raw in lines:
        line = raw.rstrip("\r\n")
        if not line.startswith("{"):
            continue
        try:
            r = json.loads(line)
            dev, seq = r["device"]["id"], int(r["seq"])
        except (ValueError, KeyError, TypeError):
            continue
        d = devs.setdefault(dev, {"records": 0, "chained": 0, "start": None, "anchored_to": None, "anchors": 0,
                                  "after_anchor": 0, "keys": [], "problems": [], "_last": None, "_in": False})
        d["records"] += 1
        ch = r.get("chain") if isinstance(r.get("chain"), dict) else None
        if ch is None or "prev" not in ch:
            if d["_in"]:
                d["problems"].append(f"record {seq} has no chain link but follows chained records (inserted or edited)")
            d["_last"] = line
            continue
        d["chained"] += 1
        if not d["_in"]:
            d["start"] = "genesis" if ch["prev"] == "" else seq
            if ch["prev"] != "" and d["_last"] is not None and ch["prev"] != line_hash(d["_last"]):
                d["problems"].append(f"record {seq}: does not link to the record before it")
        elif ch["prev"] != line_hash(d["_last"]):
            d["problems"].append(f"chain broken at record {seq}: something before it was changed, removed or inserted")
            d["anchored_to"], d["after_anchor"] = None, 0      # earlier anchors no longer vouch for what follows
        d["_in"], d["_last"] = True, line
        d["after_anchor"] += 1
        if "sig" in ch or "key" in ch:
            try:
                VerifyKey(base64.b64decode(ch["key"])).verify(anchor_message(dev, seq, ch["prev"]), base64.b64decode(ch["sig"]))
                d["anchors"] += 1; d["anchored_to"] = seq; d["after_anchor"] = 0
                if ch["key"] not in d["keys"]:
                    d["keys"].append(ch["key"])
            except (BadSignatureError, ValueError, KeyError, TypeError):
                d["problems"].append(f"record {seq}: anchor signature is not valid")
    for d in devs.values():
        if len(d["keys"]) > 1:
            d["problems"].append("anchors are signed by more than one key")
        d["ok"] = not d["problems"]
        del d["_last"], d["_in"]
    return devs
