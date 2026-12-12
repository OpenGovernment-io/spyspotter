"""
sigbundle.py - signatures.bin: the signature tables as a signed file a device can take without reflashing.

Format SSG1, little-endian:
  0   4s   "SSG1"
  4   u16  format = 1
  6   u16  number of categories (must equal the firmware's: a category the firmware lacks can't be loaded)
  8   u32  table version (firmware/signatures/VERSION): a device only uses a bundle NEWER than its built-in tables
  12  u32  body length
  16  body:
        8 x u16  counts: mac, str, u16, u128, range, mfr, svc, labels
        u32      string pool length
        mac    11 B  6s prefix, u8 nibbles, u8 cat, u8 weight, u16 id
        str     9 B  u32 pool offset, u8 kind, u8 cat, u8 weight, u16 id
        u16     9 B  u16 value, u8 kind, u8 cat, u8 weight, u16 id, u16 and_uuid16
        u128    8 B  u32 pool offset, u8 cat, u8 weight, u16 id
        range   8 B  u16 lo, u16 hi, u8 cat, u8 weight, u16 id
        mfr     8 B  u16 key, u8 offset, u8 byte, u8 cat, u8 weight, u16 id      (svc: the same)
        labels  6 B  u16 id, u32 pool offset                                     (sorted by id)
        pool         NUL-terminated UTF-8 strings
  16+body  64 B  Ed25519 signature of everything before it, by the project's signing key

The rows come from gen_signatures.tables(), the same function that writes the firmware's built-in header.
The firmware side is firmware/lib/signatures/sigbundle.h; its public key is pinned in sigkey.h.
Rules (follow gate, minimum RSSI, standard services) are not in the bundle: they stay in the firmware.
"""
import base64
import json
import struct
from pathlib import Path

import gen_signatures

MAGIC, FORMAT = b"SSG1", 1
HEAD = struct.Struct("<4sHHII")
COUNTS = struct.Struct("<8HI")
SIG_LEN = 64
MAX_SIZE = 64 * 1024                      # what the firmware will take
ROW = {"mac": struct.Struct("<6sBBBH"), "str": struct.Struct("<IBBBH"), "u16": struct.Struct("<HBBBHH"),
       "u128": struct.Struct("<IBBH"), "range": struct.Struct("<HHBBH"), "mfr": struct.Struct("<HBBBBH"),
       "svc": struct.Struct("<HBBBBH"), "labels": struct.Struct("<HI")}
ORDER = ["mac", "str", "u16", "u128", "range", "mfr", "svc", "labels"]


class BadBundle(ValueError):
    pass


def pack_tables(t, version):
    """Unsigned bundle (header + body) from gen_signatures.tables() rows."""
    pool, where = bytearray(), {}

    def s(text):
        if text not in where:
            where[text] = len(pool)
            pool.extend(text.encode("utf-8") + b"\0")
        return where[text]

    rows = {"mac": [ROW["mac"].pack(*r) for r in t["mac"]],
            "str": [ROW["str"].pack(s(v), k, c, w, sid) for v, k, c, w, sid in t["str"]],
            "u16": [ROW["u16"].pack(*r) for r in t["u16"]],
            "u128": [ROW["u128"].pack(s(v), c, w, sid) for v, c, w, sid in t["u128"]],
            "range": [ROW["range"].pack(*r) for r in t["range"]],
            "mfr": [ROW["mfr"].pack(*r) for r in t["mfr"]],
            "svc": [ROW["svc"].pack(*r) for r in t["svc"]],
            "labels": [ROW["labels"].pack(sid, s(text)) for sid, text in t["labels"]]}
    body = COUNTS.pack(*[len(rows[k]) for k in ORDER], len(pool)) + b"".join(b"".join(rows[k]) for k in ORDER) + bytes(pool)
    return HEAD.pack(MAGIC, FORMAT, len(t["cats"]), version, len(body)) + body


def build(signing_key, version=None, src=gen_signatures.SRC):
    """Signed signatures.bin from signatures.json. signing_key: nacl.signing.SigningKey."""
    d = json.loads(Path(src).read_text())
    unsigned = pack_tables(gen_signatures.tables(d), gen_signatures.version() if version is None else version)
    blob = unsigned + signing_key.sign(unsigned).signature
    if len(blob) > MAX_SIZE:
        raise BadBundle(f"bundle is {len(blob)} bytes: the firmware takes at most {MAX_SIZE}")
    return blob


def parse(blob, public_key=None):
    """-> {"version", "cats", "counts": {...}, "tables": {...}, "labels": {id: text}}. Raises BadBundle.
    public_key (32 raw bytes): also check the signature, as the firmware does."""
    if len(blob) < HEAD.size + COUNTS.size + SIG_LEN:
        raise BadBundle("too short to be a signature bundle")
    magic, fmt, ncats, version, blen = HEAD.unpack_from(blob)
    if magic != MAGIC or fmt != FORMAT:
        raise BadBundle("not an SSG1 signature bundle")
    if len(blob) != HEAD.size + blen + SIG_LEN:
        raise BadBundle("length does not match the header")
    if public_key is not None:
        from nacl.exceptions import BadSignatureError
        from nacl.signing import VerifyKey
        try:
            VerifyKey(public_key).verify(blob[:-SIG_LEN], blob[-SIG_LEN:])
        except BadSignatureError:
            raise BadBundle("signature is not valid for this key") from None
    body = blob[HEAD.size:HEAD.size + blen]
    *counts, plen = COUNTS.unpack_from(body)
    off = COUNTS.size
    need = off + sum(n * ROW[k].size for k, n in zip(ORDER, counts)) + plen
    if need != blen or (plen and body[-1] != 0):
        raise BadBundle("tables do not fit the body")
    pool = body[blen - plen:]

    def text(o):
        if o >= plen:
            raise BadBundle("string offset outside the pool")
        return pool[o:pool.index(b"\0", o)].decode("utf-8")

    tables = {}
    for k, n in zip(ORDER, counts):
        tables[k] = [ROW[k].unpack_from(body, off + i * ROW[k].size) for i in range(n)]
        off += n * ROW[k].size
    for k in ORDER[:-1]:
        ci = {"mac": 2, "str": 2, "u16": 2, "u128": 1, "range": 2, "mfr": 3, "svc": 3}[k]
        if any(r[ci] >= ncats for r in tables[k]):
            raise BadBundle("a row names a category the bundle does not have")
    tables["str"] = [(text(o), *rest) for o, *rest in tables["str"]]
    tables["u128"] = [(text(o), *rest) for o, *rest in tables["u128"]]
    labels = {sid: text(o) for sid, o in tables.pop("labels")}
    return {"version": version, "cats": ncats, "counts": dict(zip(ORDER, counts)), "tables": tables, "labels": labels}


def chunks(blob, size=768):
    """Base64 pieces for the USB upload ({"cmd":"sigs","op":"data","b64":...})."""
    return [base64.b64encode(blob[i:i + size]).decode() for i in range(0, len(blob), size)]


KEY_HEADER = Path(__file__).resolve().parents[1] / "firmware" / "lib" / "signatures" / "sigkey.h"


def pinned_key(path=KEY_HEADER):
    """The public key the firmware is built with (sigkey.h), or None if none is pinned (all zero)."""
    import re
    body = Path(path).read_text().split("SIG_PUBKEY[32]", 1)[1]
    key = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]{2})", body)[:32])
    return key if len(key) == 32 and any(key) else None


def key_header(public_key):
    """firmware/lib/signatures/sigkey.h for a pinned public key (32 raw bytes)."""
    rows = [", ".join(f"0x{b:02x}" for b in public_key[i:i + 8]) for i in range(0, 32, 8)]
    return ("// The project's signature-bundle key (Ed25519 public half). Written by `spy sigkey --pin`.\n"
            "// All zero = no key pinned: every signatures.bin is refused and the built-in tables are used.\n"
            "#pragma once\n#include <stdint.h>\n\n"
            "static const uint8_t SIG_PUBKEY[32] = {\n  " + ",\n  ".join(rows) + "};\n")


if __name__ == "__main__":       # CI: a bundle signed with the public test seed, for tools/test_sigbundle.cpp
    import sys
    from nacl.signing import SigningKey
    out, ver = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else gen_signatures.version() + 1
    Path(out).write_bytes(build(SigningKey(bytes(range(32))), ver))
    print(f"test bundle (throwaway key, version {ver}) -> {out}")
