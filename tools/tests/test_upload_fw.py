"""Device uploads (firmware/lib/common/upload.h, firmware 0.12.0): the batches the bridge builds are opened here
with the code `spy pull` uses. The .bin files in tests/data were written by tools/test_upload.cpp (the firmware's
own code, built for a PC); CI rebuilds them and points UPLOAD_FW_DIR at the fresh copies.
Run: python -m unittest discover -s tools/tests"""
import base64
import json
import os
import re
import sqlite3
import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import contrib  # noqa: E402
import ssdf  # noqa: E402

try:
    from nacl.public import PrivateKey, SealedBox
except ImportError:
    PrivateKey = None

DATA = Path(os.environ.get("UPLOAD_FW_DIR") or Path(__file__).resolve().parent / "data")
HEADER = (ROOT / "firmware/lib/common/upload.h").read_text(encoding="utf-8")
SK = bytes(range(32, 64))                        # the test's owner / project secret key
SEED = bytes(range(32))                          # the test's account


class Constants(unittest.TestCase):
    def test_project_key_is_the_pinned_one(self):
        pinned = json.loads(contrib.PROJECT_JSON.read_text())["public_key"]
        self.assertEqual(re.search(r'PROJECT_PK_B64\[\] = "([^"]+)"', HEADER).group(1), pinned)

    def test_inbox_address(self):
        self.assertEqual(re.search(r'CONTRIB_URL\[\] = "([^"]+)"', HEADER).group(1), contrib.UPLOAD_URL)

    def test_public_categories(self):
        cats = re.search(r"PUBLIC_CATS\[\] = \{([^}]+)\}", HEADER).group(1)
        self.assertEqual(set(re.findall(r'"(\w+)"', cats)), set(ssdf.PUBLIC_ALLOWED))


@unittest.skipIf(PrivateKey is None, "pynacl not installed")
class Batches(unittest.TestCase):
    def test_private_batch_is_what_pull_reads(self):
        text = SealedBox(PrivateKey(SK)).decrypt((DATA / "fw_private.bin").read_bytes()).decode("utf-8")
        recs = [ssdf.normalize(json.loads(l)) for l in text.splitlines() if l.startswith("{")]
        self.assertEqual([r["seq"] for r in recs], [7, 8])
        self.assertIn("#SEAL1 abc", text.splitlines())

    def test_contributor_batch_opens_and_is_credited(self):
        acct, pk, meta = contrib.open_batch((DATA / "fw_contrib.bin").read_bytes(), SK)
        me = {"spy_account": 1, "seed": base64.b64encode(SEED).decode()}
        self.assertEqual(acct, contrib.account_id(contrib.public_key(me)))
        self.assertEqual((meta["name"], meta["listed"], meta["client"]), ("Elm St watch", True, "spy-fw/0.12.0"))
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE records (dev TEXT, seq INTEGER, time TEXT, lat REAL, lon REAL, sensor TEXT, "
                    "category TEXT, json TEXT, PRIMARY KEY (dev, seq))")
        self.assertEqual(contrib.store_batch(con, acct, pk, meta, "2026-11-19T12:05:00Z"), (2, 0))
        self.assertEqual(con.execute("SELECT name, listed FROM accounts").fetchone(), ("Elm St watch", 1))

    def test_anonymous_unlisted_batch(self):
        _, _, meta = contrib.open_batch((DATA / "fw_contrib_anon.bin").read_bytes(), SK)
        self.assertIsNone(meta["name"]); self.assertFalse(meta["listed"]); self.assertEqual(len(meta["records"]), 2)

    def test_a_changed_batch_is_refused(self):
        blob = bytearray((DATA / "fw_contrib.bin").read_bytes()); blob[-5] ^= 1
        with self.assertRaises(contrib.BadBatch):
            contrib.open_batch(bytes(blob), SK)


if __name__ == "__main__":
    unittest.main()
