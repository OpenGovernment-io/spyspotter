"""Offline vendor tagging (tools/oui.py, spy oui / vendors / convert --vendors). Uses tiny fixture CSVs
shaped like the IEEE listings, never the network."""
import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
SAMPLE = TOOLS.parent / "docs" / "examples" / "sample.jsonl"
sys.path.insert(0, str(TOOLS))
import oui  # noqa: E402
import ssdf  # noqa: E402

HEAD = "Registry,Assignment,Organization Name,Organization Address\n"
FIXTURE = {
    "oui.csv": HEAD + 'MA-L,B41E52,Flock Safety,1160 Howell Mill Rd NW Atlanta GA US 30318 \n'
                      'MA-L,58D56E,"D-Link  International",Singapore\n'
                      'MA-L,70B3D5,IEEE Registration Authority,Piscataway NJ US\n'
                      'MA-L,C0FFEE,Coffee Radios,Somewhere\n'
                      'MA-L,ZZZZZZ,Broken row,\n',
    "mam.csv": HEAD + "MA-M,58D56E1,Small Block Co,Elsewhere\n",
    "oui36.csv": HEAD + "MA-S,70B3D5123,Tiny Sensor Ltd,Nowhere\n",
    "iab.csv": HEAD + "IAB,0050C2F71,RF Code,Austin TX US\n",
}


def fixture_dir():
    d = Path(tempfile.mkdtemp())
    for name, text in FIXTURE.items():
        (d / name).write_text(text, encoding="utf-8")
    return d


def wifi(mac, **kw):
    return {"ssdf": "1.0", "device": {"id": "t"}, "seq": 1, "sensor": "wifi", "category": "FLOCK",
            "target": {"mac": mac}, **kw}


class Lookup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = fixture_dir() / "oui.tsv"
        cls.n = oui.import_dir(cls.path.parent, cls.path, fetched="2026-11-14")
        cls.db = oui.Db(cls.path)

    def test_build_records_provenance(self):
        self.assertEqual(self.n, 7)                        # the broken row is skipped
        self.assertEqual(len(self.db), 7)
        self.assertEqual(self.db.fetched, "2026-11-14")
        self.assertEqual([s.split()[0] for s in self.db.sources], ["MA-L", "MA-M", "MA-S", "IAB"])
        self.assertTrue(all("sha256=" in s for s in self.db.sources))

    def test_longest_assignment_wins(self):
        self.assertEqual(self.db.lookup("58:d5:6e:12:34:56"), ("MA-M", "58d56e1", "Small Block Co"))
        self.assertEqual(self.db.lookup("58:d5:6e:22:34:56"), ("MA-L", "58d56e", "D-Link International"))
        self.assertEqual(self.db.lookup("70:b3:d5:12:34:56"), ("MA-S", "70b3d5123", "Tiny Sensor Ltd"))
        self.assertEqual(self.db.lookup("00:50:c2:f7:10:01"), ("IAB", "0050c2f71", "RF Code"))

    def test_subdivided_block_is_not_a_vendor(self):
        self.assertIsNone(self.db.lookup("70:b3:d5:99:00:00"))
        self.assertEqual(oui.classify(wifi("70:b3:d5:99:00:00"), self.db)[0], oui.UNLISTED)

    def test_refusals(self):
        self.assertEqual(oui.classify(wifi("b6:1e:52:aa:bb:cc"), self.db), (oui.RANDOMIZED, None))   # local bit
        self.assertEqual(oui.classify(wifi("da:a1:19:00:00:01"), self.db)[0], oui.RANDOMIZED)
        self.assertEqual(oui.classify(wifi("01:00:5e:00:00:01"), self.db)[0], oui.NO_MAC)            # multicast
        self.assertEqual(oui.classify(wifi("nope"), self.db)[0], oui.NO_MAC)
        self.assertEqual(oui.classify({"sensor": "ir", "category": "IR_ILLUMINATOR"}, self.db)[0], oui.NO_MAC)

    def test_ble_needs_public_address_type(self):
        # a BLE random static address can have the local bit clear: c0:ff:ee is a real-looking OUI here
        def ble(**t):
            return {**wifi("c0:ff:ee:12:34:56"), "sensor": "ble", "target": {"mac": "c0:ff:ee:12:34:56", **t}}
        self.assertEqual(oui.classify(ble(), self.db), (oui.BLE, None))                     # firmware < 0.5.1
        self.assertEqual(oui.classify(ble(addr_type="random"), self.db), (oui.RANDOMIZED, None))
        outcome, v = oui.classify(ble(addr_type="public"), self.db)
        self.assertEqual((outcome, v["name"]), (oui.VENDOR, "Coffee Radios"))
        self.assertEqual(oui.classify(ble(addr_type="public", mac="c2:ff:ee:12:34:56"), self.db)[0], oui.RANDOMIZED)
        r, _ = oui.tag(ble(addr_type="public"), self.db)
        self.assertEqual(ssdf.validate(r), [])

    def test_zigbee_eui64(self):
        def z(eui, **t):
            return {"ssdf": "1.3", "device": {"id": "t"}, "seq": 1, "sensor": "ieee802154", "category": "NEW_DEVICE",
                    "target": {"pan_id": "1a62", "short_addr": "4f3c", "eui64": eui, **t}}
        outcome, v = oui.classify(z("b4:1e:52:00:01:23:45:67", proto="zigbee"), self.db)   # same registries as MACs
        self.assertEqual((outcome, v["name"], v["prefix"]), (oui.VENDOR, "Flock Safety", "b41e52"))
        self.assertEqual(oui.classify(z("70:b3:d5:12:30:00:00:01", proto="zigbee"), self.db)[1]["registry"], "MA-S")
        # Thread devices make their 64-bit address up; so might a network we could not name
        self.assertEqual(oui.classify(z("b4:1e:52:00:01:23:45:67", proto="thread"), self.db), (oui.RANDOMIZED, None))
        self.assertEqual(oui.classify(z("b4:1e:52:00:01:23:45:67"), self.db), (oui.RANDOMIZED, None))
        no_addr = z("x", proto="zigbee"); del no_addr["target"]["eui64"]                    # only some frames carry it
        self.assertEqual(oui.classify(no_addr, self.db), (oui.NO_MAC, None))
        r, _ = oui.tag(z("b4:1e:52:00:01:23:45:67", proto="zigbee"), self.db)
        self.assertEqual((r["ssdf"], ssdf.validate(r)), ("1.3", []))

    def test_tag(self):
        r, outcome = oui.tag(wifi("b4:1e:52:aa:bb:cc"), self.db)
        self.assertEqual(outcome, oui.VENDOR)
        self.assertEqual(r["ssdf"], "1.1")
        self.assertEqual(r["target"]["vendor"],
                         {"name": "Flock Safety", "registry": "MA-L", "prefix": "b41e52", "db": "2026-11-14"})
        self.assertEqual(ssdf.validate(r), [])
        # re-tagging replaces a stale vendor; a refused record loses one it should never have had
        stale = wifi("b6:1e:52:aa:bb:cc", ssdf="1.1")
        stale["target"]["vendor"] = {"name": "Old", "registry": "MA-L", "prefix": "b61e52"}
        r2, outcome = oui.tag(stale, self.db)
        self.assertEqual(outcome, oui.RANDOMIZED)
        self.assertNotIn("vendor", r2["target"])
        self.assertIn("vendor", stale["target"])          # input not mutated

    def test_schema_rejects_bad_vendor(self):
        r, _ = oui.tag(wifi("b4:1e:52:aa:bb:cc"), self.db)
        if not ssdf._schema_validator():
            self.skipTest("jsonschema not installed")
        bad = {**r, "target": {**r["target"], "vendor": {"name": "X", "registry": "XX", "prefix": "b41e52"}}}
        self.assertTrue(ssdf.validate(bad))
        self.assertTrue(ssdf.validate({**r, "target": {**r["target"], "addr_type": "static"}}))

    def test_missing_file_is_an_error(self):
        d = fixture_dir(); (d / "mam.csv").unlink()
        with self.assertRaises(FileNotFoundError):
            oui.import_dir(d, d / "oui.tsv")
        (d / "mam.csv").write_text(HEAD, encoding="utf-8")
        with self.assertRaises(ValueError):
            oui.import_dir(d, d / "oui.tsv")


class Cli(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(TOOLS / "spy.py"), *args], capture_output=True, text=True,
                              env={"SPY_HOME": self.home, "HOME": self.home, "USERPROFILE": self.home,
                                   "PATH": "/usr/bin:/bin", "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")})

    def test_no_database_says_how_to_get_one(self):
        p = self.run_cli("vendors", str(SAMPLE))
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("spy oui --update", p.stderr)

    def test_oui_vendors_convert(self):
        p = self.run_cli("oui", "--from", str(fixture_dir()), "--fetched", "2026-11-14",
                         "b4:1e:52:aa:bb:cc", "d2:11:22:33:44:55")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Flock Safety  (MA-L b41e52)", p.stdout)
        self.assertIn("randomized", p.stdout)

        # strip the sample's tags, then put them back
        raw = Path(tempfile.mkdtemp()) / "raw.jsonl"
        lines = []
        for r in ssdf.load([str(SAMPLE)]):
            (r.get("target") or {}).pop("vendor", None)
            lines.append(json.dumps(r))
        raw.write_text("\n".join(lines) + "\n", encoding="utf-8")
        out = raw.with_name("tagged.jsonl")
        p = self.run_cli("vendors", str(raw), "-o", str(out))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Flock Safety", p.stdout)
        self.assertEqual(sorted(ssdf.load([str(out)]), key=ssdf.key), sorted(ssdf.load([str(SAMPLE)]), key=ssdf.key))

        csv_out = raw.with_name("x.csv")
        p = self.run_cli("convert", str(raw), "--to", "csv", "--vendors", "-o", str(csv_out))
        self.assertEqual(p.returncode, 0, p.stderr)
        rows = list(csv.DictReader(open(csv_out, encoding="utf-8")))
        self.assertEqual({r["vendor"] for r in rows if r["category"] == "FLOCK"}, {"Flock Safety"})
        self.assertEqual({r["vendor"] for r in rows if r["category"] != "FLOCK"}, {""})


if __name__ == "__main__":
    unittest.main()
