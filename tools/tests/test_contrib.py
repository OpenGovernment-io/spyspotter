"""Anonymous contributor accounts, signed batches and the leaderboard (tools/contrib.py)."""
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import contrib  # noqa: E402
import ssdf  # noqa: E402

try:
    from nacl.public import PrivateKey
except ImportError:                                  # pragma: no cover
    PrivateKey = None


def rec(dev, seq, cat="FLOCK", lat=41.30, lon=-72.90, t="2026-10-01T12:00:00Z"):
    return {"ssdf": "1.0", "device": {"id": dev}, "seq": seq, "time": t, "location": {"lat": lat, "lon": lon},
            "sensor": "wifi", "category": cat, "signal": {"rssi_dbm": -60}}


def fresh_db():
    con = sqlite3.connect(":memory:")
    con.execute("""CREATE TABLE records (dev TEXT, seq INTEGER, time TEXT, lat REAL, lon REAL, sensor TEXT,
                   category TEXT, json TEXT, PRIMARY KEY (dev, seq))""")
    contrib.init_db(con)
    return con


@unittest.skipIf(PrivateKey is None, "pynacl not installed")
class Batches(unittest.TestCase):
    def setUp(self):
        self.sk = PrivateKey.generate()
        self.pk = bytes(self.sk.public_key)

    def test_roundtrip(self):
        a = contrib.new_account("Elm St watch")
        aid, pk, meta = contrib.open_batch(contrib.make_batch([rec("det-01", 1)], a, self.pk), bytes(self.sk))
        self.assertEqual(aid, contrib.account_id(contrib.public_key(a)))
        self.assertRegex(aid, r"^[a-z2-7]{16}$")
        self.assertEqual(meta["name"], "Elm St watch")
        self.assertEqual(meta["records"][0]["seq"], 1)

    def test_tampering_and_wrong_key(self):
        from nacl.public import PublicKey, SealedBox
        a = contrib.new_account()
        with self.assertRaises(contrib.BadBatch):
            contrib.open_batch(contrib.make_batch([], a, self.pk), bytes(PrivateKey.generate()))
        # re-seal a batch with one payload byte changed: the signature must fail
        plain = bytearray(SealedBox(self.sk).decrypt(contrib.make_batch([rec("d", 1)], a, self.pk)))
        plain[-3] ^= 1
        with self.assertRaisesRegex(contrib.BadBatch, "signature"):
            contrib.open_batch(SealedBox(PublicKey(self.pk)).encrypt(bytes(plain)), bytes(self.sk))
        with self.assertRaises(contrib.BadBatch):
            contrib.open_batch(SealedBox(PublicKey(self.pk)).encrypt(b"hello"), bytes(self.sk))

    def test_names(self):
        self.assertEqual(contrib.clean_name("  Elm   St  "), "Elm St")
        for bad in ("ab", "x" * 25, "<script>", "-dash", "dash-", "a‮b c"):
            self.assertIsNone(contrib.clean_name(bad), bad)
        with self.assertRaises(ValueError):
            contrib.new_account("<b>")


class Records(unittest.TestCase):
    def test_public_only(self):
        keep, other = contrib.public_only([rec("d", 1), rec("d", 2, "TRACKER"), rec("d", 3, "GLASSES"),
                                           {**rec("d", 4), "location": None}])
        self.assertEqual([r["seq"] for r in keep], [1]); self.assertEqual(other, 3)

    def test_store_namespaces_and_drops(self):
        con = fresh_db()
        meta = {"v": 1, "name": "A one", "listed": True, "records": [rec("det-01", 1), rec("det-01", 2, "TRACKER"),
                                                                      {"junk": 1}]}
        self.assertEqual(contrib.store_batch(con, "aaaa", "pk", meta, "2026-10-02T00:00:00Z"), (1, 2))
        meta2 = {"v": 1, "name": None, "listed": False, "records": [rec("det-01", 1)]}
        self.assertEqual(contrib.store_batch(con, "bbbb", "pk", meta2, "2026-10-03T00:00:00Z"), (1, 0))
        self.assertEqual(sorted(r[0] for r in con.execute("SELECT dev FROM records")), ["aaaa/det-01", "bbbb/det-01"])
        # a re-sent record keeps its first receive time; the newest batch sets name/listing
        contrib.store_batch(con, "aaaa", "pk", {"v": 1, "name": "A two", "listed": True, "records": [rec("det-01", 1)]},
                            "2026-09-01T00:00:00Z")
        self.assertEqual(con.execute("SELECT received FROM credits WHERE dev='aaaa/det-01'").fetchone()[0],
                         "2026-09-01T00:00:00Z")
        self.assertEqual(con.execute("SELECT name FROM accounts WHERE id='aaaa'").fetchone()[0], "A one")


class Leaderboard(unittest.TestCase):
    def test_first_received_wins(self):
        con = fresh_db()
        site_a, site_b, site_c = (41.30, -72.90, "FLOCK"), (41.40, -72.80, "FLOCK"), (41.50, -72.70, "ALPR")
        # A: alice backdated her record but bob's upload reached the server first -> bob
        contrib.store_batch(con, "alice", "pk", {"v": 1, "name": "Alice", "listed": True,
                            "records": [rec("d", 1, t="2020-01-01T00:00:00Z"), rec("d", 2, "ALPR", 41.5001, -72.7)]},
                            "2026-10-05T00:00:00Z")
        contrib.store_batch(con, "bobbb", "pk", {"v": 1, "name": "Bob", "listed": True,
                            "records": [rec("d", 1, lat=41.3005)]}, "2026-10-04T00:00:00Z")
        # B: the project's own device saw it first (record time) -> nobody gets the point
        con.execute("INSERT INTO records VALUES ('det-01',1,'2026-09-01T00:00:00Z',41.4,-72.8,'wifi','FLOCK','{}')")
        contrib.store_batch(con, "carol", "pk", {"v": 1, "name": None, "listed": False,
                            "records": [rec("d", 1, lat=41.4, lon=-72.8)]}, "2026-10-01T00:00:00Z")
        b = contrib.leaderboard(con, [site_a, site_b, site_c], month="2026-11")
        self.assertEqual([(e["name"], e["finds"]) for e in b["entries"]], [("Alice #alic", 1), ("Bob #bobb", 1)])
        self.assertEqual([e["rank"] for e in b["entries"]], [1, 1])
        self.assertEqual((b["confirmed_sites"], b["credited"], b["unlisted_finds"]), (3, 2, 0))
        # carol is unlisted, wins B once the project record is gone, and is counted but not named
        con.execute("DELETE FROM records WHERE dev='det-01'")
        b = contrib.leaderboard(con, [site_b], month="2026-11")
        self.assertEqual((b["entries"], b["unlisted_finds"]), ([], 1))
        # hidden accounts drop off the board
        b = contrib.leaderboard(con, [site_a, site_c], hide={"bobbb"}, month="2026-11")
        self.assertEqual([e["name"] for e in b["entries"]], ["Alice #alic"])
        self.assertNotIn("lat", json.dumps(b)); self.assertNotIn("2026-10", json.dumps(b))

    def test_ids_are_unique(self):
        # Two accounts choose the same anonymous ID (any case): the first to reach the server keeps it.
        con = fresh_db()
        site_a, site_b = (41.30, -72.90, "FLOCK"), (41.40, -72.80, "FLOCK")
        contrib.store_batch(con, "first", "pk", {"v": 1, "name": "Elm St", "listed": True,
                            "records": [rec("d", 1)]}, "2026-10-01T00:00:00Z")
        contrib.store_batch(con, "later", "pk", {"v": 1, "name": "elm st", "listed": True,
                            "records": [rec("d", 1, lat=41.4, lon=-72.8)]}, "2026-10-02T00:00:00Z")
        b = contrib.leaderboard(con, [site_a, site_b], month="2026-11")
        self.assertEqual(sorted(e["name"] for e in b["entries"]), ["Elm St #firs", "anon #late"])
        self.assertIsNone(contrib.clean_name("anon")); self.assertIsNone(contrib.clean_name("ANON"))


@unittest.skipIf(PrivateKey is None, "pynacl not installed")
class Cli(unittest.TestCase):
    def run_cli(self, home, *args):
        env = {**os.environ, "SPY_HOME": home}
        p = subprocess.run([sys.executable, str(TOOLS / "spy.py"), *args], capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout

    def test_end_to_end(self):
        import base64
        tmp = Path(tempfile.mkdtemp())
        project, alice = str(tmp / "project"), str(tmp / "alice")
        os.makedirs(project)
        sk = PrivateKey.generate()
        (Path(project) / "private.key").write_bytes(bytes(sk))
        pk = base64.b64encode(bytes(sk.public_key)).decode()
        env = {**os.environ, "SPY_HOME": alice}
        for args in (["account", "--new"], ["account", "--new", "--name", "anon"]):   # an anonymous ID must be chosen
            p = subprocess.run([sys.executable, str(TOOLS / "spy.py"), *args], capture_output=True, text=True, env=env)
            self.assertNotEqual(p.returncode, 0); self.assertIn("anonymous ID", p.stderr)
        out = self.run_cli(alice, "account", "--new", "--name", "Elm St")
        self.assertIn('"Elm St #', out)
        log = tmp / "log.jsonl"
        log.write_text("\n".join(json.dumps(r) for r in [rec("det-01", 1), rec("det-01", 2, "TRACKER")]) + "\n")
        self.assertIn("1 fixed-infrastructure", self.run_cli(alice, "upload", str(log), "--public-key", pk,
                                                               "--save-dir", str(tmp / "inbox")))
        (tmp / "inbox" / ("0" * 32 + ".bin")).write_bytes(b"garbage")
        out = self.run_cli(project, "pull", "--contrib", "--from-dir", str(tmp / "inbox"))
        self.assertIn("1 contributor batches from 1 accounts: 1 records stored", out)
        self.assertIn("1 rejected", out)
        sites = tmp / "cameras.geojson"
        sites.write_text(json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-72.9, 41.3]},
             "properties": {"category": "FLOCK"}}]}))
        self.run_cli(project, "leaderboard", "--sites", str(sites), "--out", str(tmp / "lb.json"))
        board = json.loads((tmp / "lb.json").read_text())
        self.assertEqual(board["entries"][0]["finds"], 1)
        self.assertTrue(board["entries"][0]["name"].startswith("Elm St #"))
        self.run_cli(alice, "account", "--unlisted")
        self.assertIn("left off", self.run_cli(alice, "account"))


if __name__ == "__main__":
    unittest.main()
