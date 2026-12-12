"""Tests for the SSDF tools. Run: python -m unittest discover -s tools/tests"""
import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
ROOT = TOOLS.parent
SAMPLE = ROOT / "docs" / "examples" / "sample.jsonl"
sys.path.insert(0, str(TOOLS))
import exporters  # noqa: E402
import ssdf  # noqa: E402

LEGACY = {"dev": "det-01", "seq": 7, "t": "2026-05-01T10:00:00Z", "lat": 41.3, "lon": -72.9, "src": "wifi",
          "type": "FLOCK", "id": "B4:1E:52:00:00:01", "rssi": -61, "msg": "Flock camera"}


class Schema(unittest.TestCase):
    def test_sample_is_valid(self):
        recs = ssdf.load([str(SAMPLE)], strict=True)
        self.assertGreater(len(recs), 50)
        for r in recs:
            self.assertEqual(ssdf.validate(r), [], r)

    def test_legacy_upgrade_is_valid(self):
        r = ssdf.normalize(dict(LEGACY))
        self.assertEqual(ssdf.validate(r), [])
        self.assertEqual(r["target"]["mac"], "b4:1e:52:00:00:01")
        self.assertEqual(ssdf.latlon(r), (41.3, -72.9))
        self.assertEqual(ssdf.normalize({**LEGACY, "type": "RH"})["category"], "CELL_SITE_SIMULATOR")

    def test_bad_records(self):
        with self.assertRaises(ssdf.Invalid):
            ssdf.normalize({"ssdf": "2.0"})
        with self.assertRaises(ssdf.Invalid):
            ssdf.normalize({"hello": 1})
        r = next(x for x in ssdf.load([str(SAMPLE)]) if x.get("target"))
        self.assertTrue(ssdf.validate({**r, "category": "NOPE"}))
        self.assertTrue(ssdf.validate({**r, "target": {"mac": "B4-1E"}}))

    def test_dongle_and_host_location(self):
        """SSDF 1.4: tier dongle, and a position the phone gave (location.source)."""
        r = {"ssdf": "1.4", "device": {"id": "d-01", "tier": "dongle", "firmware": "0.10.0"}, "seq": 3,
             "time": "2026-11-18T14:03:07Z", "uptime_s": 61,
             "location": {"lat": 41.3072, "lon": -72.920133, "accuracy_m": 12, "source": "host"},
             "sensor": "wifi", "category": "FLOCK", "target": {"mac": "b4:1e:52:aa:bb:cc"}}
        self.assertEqual(ssdf.validate(r), [])
        self.assertEqual(ssdf.latlon(ssdf.normalize(dict(r))), (41.3072, -72.920133))
        self.assertEqual(ssdf.validate({**r, "time": None, "location": None}), [])
        if ssdf._schema_validator():                       # the fallback checks don't look at these keys
            self.assertTrue(ssdf.validate({**r, "location": {**r["location"], "source": "guess"}}))
            self.assertTrue(ssdf.validate({**r, "device": {**r["device"], "tier": "stick"}}))
        # the tier list is the firmware's
        tier_h = (ROOT / "firmware" / "lib" / "common" / "tier.h").read_text()
        import re
        schema = json.loads(ssdf.SCHEMA_PATH.read_text())
        self.assertEqual(sorted(schema["properties"]["device"]["properties"]["tier"]["enum"]),
                         sorted(set(re.findall(r'#define TIER_NAME "(\w+)"', tier_h))))

    def test_schema_categories_match_firmware(self):
        schema = json.loads(ssdf.SCHEMA_PATH.read_text())
        self.assertEqual(set(schema["properties"]["category"]["enum"]), set(ssdf.CATEGORIES))
        gen = (ROOT / "firmware" / "lib" / "signatures" / "signatures_gen.h").read_text()
        for c in ssdf.SIGNATURE_CATEGORIES:
            self.assertIn(f'"{c}"', gen)


    def test_settings_categories_match(self):
        import re
        want = [c for c in ssdf.CATEGORIES if c != "STATUS"]
        h = (ROOT / "firmware" / "lib" / "common" / "settings.h").read_text()
        cats = re.findall(r'"([A-Z_]+)"', h[h.index("CATS[] = {"):h.index("};", h.index("CATS[] = {"))])
        self.assertEqual(cats, want)


class Exporters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recs = ssdf.load([str(SAMPLE)])
        cls.tmp = Path(tempfile.mkdtemp())

    def test_private_formats(self):
        for fmt, fn in exporters.PRIVATE_FORMATS.items():
            out = self.tmp / f"x{exporters.EXT[fmt]}" if fmt != "rfparty" else self.tmp / "rf"
            self.assertIn(" ", fn(self.recs, out))
        ET.parse(self.tmp / "x.kml"); ET.parse(self.tmp / "x.gpx"); ET.parse(self.tmp / "rf" / "track.gpx")
        gj = json.loads((self.tmp / "x.geojson").read_text())
        self.assertTrue(all(f["geometry"]["coordinates"][0] < 0 for f in gj["features"]))   # lon first
        lines = (self.tmp / "x.jsonl").read_text().splitlines()
        self.assertEqual(len(lines), len(self.recs))

    def test_wigle_layout(self):
        out = self.tmp / "w.csv"
        exporters.to_wigle(self.recs, out)
        with out.open() as f:
            rows = list(csv.reader(f))
        self.assertTrue(rows[0][0] == "WigleWifi-1.6")
        self.assertEqual(rows[1], ["MAC", "SSID", "AuthMode", "FirstSeen", "Channel", "RSSI", "CurrentLatitude",
                                   "CurrentLongitude", "AltitudeMeters", "AccuracyMeters", "RCOIs", "MfgrId", "Type"])
        self.assertTrue({r[-1] for r in rows[2:]} <= {"WIFI", "BLE"})
        self.assertRegex(rows[2][3], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")

    def test_rfparty_shape(self):
        exporters.to_rfparty(self.recs, self.tmp / "rf2")
        db = json.loads((self.tmp / "rf2" / "scan.db.json").read_text())
        names = {c["name"]: c for c in db["collections"]}
        self.assertEqual(set(names), {"ble", "wifi", "homeState"})
        for d in names["ble"]["data"]:
            self.assertIsInstance(d["advertisement"]["serviceUuids"], list)
            self.assertTrue(d["seen"] and all(isinstance(s["timestamp"], int) for s in d["seen"]))

    def test_public_never_leaks(self):
        cl = exporters.public_clusters(self.recs, ["FLOCK", "ALPR", "ACOUSTIC"], min_hits=1)
        out = self.tmp / "pub.geojson"
        exporters.to_public_geojson(cl, out)
        text = out.read_text()
        for leak in ("b4:1e:52", "Flock-A1B2C3", "c0:ff:ee", "T13:", "det-01", "sig0"):
            self.assertNotIn(leak, text)
        cats = {f["properties"]["category"] for f in json.loads(text)["features"]}
        self.assertTrue(cats <= ssdf.PUBLIC_ALLOWED)

    def test_public_refuses_personal_categories(self):
        for bad in ("TRACKER", "CELL_SITE_SIMULATOR", "GLASSES", "BODYCAM"):
            with self.assertRaises(ValueError):
                exporters.public_clusters(self.recs, [bad])

    def test_exclude_zone(self):
        all_ = exporters.public_clusters(self.recs, ["FLOCK"])
        self.assertTrue(all_)
        c = all_[0]
        none = exporters.public_clusters(self.recs, ["FLOCK"], exclude=[((c["lat"], c["lon"]), 500)])
        self.assertEqual(none, [])

    def test_osm(self):
        out = self.tmp / "c.osm"
        exporters.to_osm(exporters.public_clusters(self.recs, ["FLOCK", "ACOUSTIC"], min_hits=1), out)
        nodes = ET.parse(out).getroot().findall("node")
        self.assertTrue(nodes)
        for n in nodes:
            self.assertTrue(int(n.get("id")) < 0)                        # new, not yet uploaded
            tags = {t.get("k"): t.get("v") for t in n.findall("tag")}
            self.assertEqual(tags["man_made"], "surveillance")
            self.assertIn("fixme", tags)


class Cli(unittest.TestCase):
    def run_cli(self, *args, **kw):
        home = tempfile.mkdtemp()     # USERPROFILE/SYSTEMROOT: Path.home() and Python need them on Windows
        env = {"SPY_HOME": home, "HOME": home, "USERPROFILE": home, "PATH": "/usr/bin:/bin",
               "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        return subprocess.run([sys.executable, str(TOOLS / "spy.py"), *args], capture_output=True, text=True,
                              env=env, **kw)

    def test_validate(self):
        self.assertEqual(self.run_cli("validate", str(SAMPLE)).returncode, 0)
        bad = Path(tempfile.mkdtemp()) / "bad.jsonl"
        bad.write_text('{"ssdf":"1.0","seq":0}\nnot json\n')
        self.assertEqual(self.run_cli("validate", str(bad)).returncode, 1)

    def test_live_strips_identifiers(self):
        import argparse
        import spy
        r = next(x for x in ssdf.load([str(SAMPLE)]) if x.get("target"))
        out = spy._shareable(r, argparse.Namespace(share_location=False, share_identifiers=False))
        self.assertNotIn("target", out); self.assertNotIn("location", out)
        out = spy._shareable(r, argparse.Namespace(share_location=True, share_identifiers=True))
        self.assertEqual(out["target"], r["target"])

    def test_live_reads_stdin(self):
        p = self.run_cli("live", input=SAMPLE.read_text())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("FLOCK", p.stdout)

    def test_export_public_refusal(self):
        p = self.run_cli("export-public", str(SAMPLE), "--categories", "TRACKER", "--out", "/tmp/x.geojson")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("refusing", p.stdout + p.stderr)


class Setup(unittest.TestCase):
    """spy setup against a fake device speaking the firmware's JSON protocol."""
    def run_setup(self, argv, board="scanner"):
        import argparse, io, contextlib
        import spy
        sent = []
        class Fake:
            def __init__(self, port): pass
            def send(self, obj, timeout=4.0):
                sent.append(obj)
                if obj["cmd"] == "hello":
                    return {"cmd": "hello", "ok": True, "board": board, "tier": "pro", "firmware": "0.4.0",
                            "configured": False, "has": {"bridge": True, "rayhunter": True, "upload": True}, "message": "bridge board"}
                if obj["cmd"] == "get":
                    return {"cmd": "get", "ok": True, "settings": {"name": "", "log": ["FLOCK", "CAMERA", "RADIO"],
                                                                   "alert": ["FLOCK", "CAMERA", "RADIO"],
                                                                   "ignore": ["00:11:22:33:44:55"]}}
                if obj["cmd"] == "locate":
                    return {"cmd": "locate", "ok": True, "locating": obj["on"]}
                if obj["cmd"] == "baseline":
                    return {"cmd": "baseline", "ok": True, "baseline": "learning" if obj["on"] else "off"}
                return {"cmd": obj["cmd"], "ok": True}
        old = spy.DeviceLink
        spy.DeviceLink = Fake
        try:
            p = argparse.ArgumentParser(); sub = p.add_subparsers()
            with contextlib.redirect_stdout(io.StringIO()):
                sys.argv = ["spy", "setup", "--port", "X", *argv]
                spy.main()
        finally:
            spy.DeviceLink = old
        return sent

    def test_upload_networks(self):
        import getpass
        answers = iter(["homepass123", ""])          # home: new password; phone: Enter = keep saved / open
        old = getpass.getpass; getpass.getpass = lambda prompt="": next(answers)
        try:
            sent = self.run_setup(["--upload-network", "home", "--upload-network", "phone"])
        finally:
            getpass.getpass = old
        self.assertEqual(sent[-1]["settings"]["upload_networks"], [{"ssid": "home", "pass": "homepass123"}, {"ssid": "phone"}])
        self.assertEqual(self.run_setup(["--no-upload-networks"])[-1]["settings"]["upload_networks"], [])
        with self.assertRaises(SystemExit):
            self.run_setup(["--upload-network", "a", "--upload-network", "a"])

    def test_flags(self):
        sent = self.run_setup(["--name", "det-01", "--volume", "3", "--alert-off", "camera"])
        s = sent[-1]["settings"]
        self.assertEqual(sent[-1]["cmd"], "set")
        self.assertEqual(s["name"], "det-01"); self.assertEqual(s["volume"], 3)
        self.assertEqual(s["alert"], ["FLOCK", "RADIO"])
        self.assertNotIn("log", s)

    def test_quiet_flags(self):
        s = self.run_setup(["--silent", "--no-leds", "--no-screen", "--gps-baud", "9600"])[-1]["settings"]
        self.assertEqual(s, {"silent": True, "leds": False, "screen": False, "gps_baud": 9600})
        self.assertEqual(self.run_setup(["--no-silent", "--leds"])[-1]["settings"], {"silent": False, "leds": True})
        self.assertEqual(self.run_setup(["--no-samples"])[-1]["settings"], {"samples": False})   # pinpoint samples (0.13.0)

    def test_ignore_sites_vibrate_locate(self):
        s = self.run_setup(["--ignore", "B4-1E-52-AA-BB-CC", "--ignore", "b4:1e:52:aa:bb:cc"])[-1]["settings"]
        self.assertEqual(s, {"ignore": ["00:11:22:33:44:55", "b4:1e:52:aa:bb:cc"]})     # added to the device's list
        s = self.run_setup(["--unignore", "00:11:22:33:44:55", "--vibrate", "--no-sites", "--site-radius", "250"])[-1]["settings"]
        self.assertEqual(s, {"ignore": [], "vibrate": True, "sites": False, "site_radius": 250})
        with self.assertRaises(SystemExit):
            self.run_setup(["--ignore", "not-a-mac"])
        sent = self.run_setup(["--locate"])
        self.assertEqual(sent[-1], {"cmd": "locate", "on": True})                       # no settings are changed
        self.assertEqual(self.run_setup(["--no-locate"])[-1], {"cmd": "locate", "on": False})
        self.assertEqual(self.run_setup(["--baseline"])[-1], {"cmd": "baseline", "on": True})
        s = self.run_setup(["--seal-log", "--public-key", "q83vEjRWeJq83vEjRWeJq83vEjRWeJq83vEjRWeJq80="])[-1]["settings"]
        self.assertEqual(s, {"seal_log": True, "recipient_pk": "q83vEjRWeJq83vEjRWeJq83vEjRWeJq83vEjRWeJq80="})

    def test_contribute(self):
        import spy
        acct = {"spy_account": 1, "seed": "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=", "name": "Elm St watch", "listed": False}
        old = spy._load_account; spy._load_account = lambda: acct
        try:
            s = self.run_setup(["--contribute"])[-1]["settings"]
        finally:
            spy._load_account = old
        self.assertEqual(s, {"contrib_seed": acct["seed"], "contrib_name": "Elm St watch", "contrib_listed": False})
        self.assertEqual(self.run_setup(["--no-contribute"])[-1]["settings"], {"contrib_seed": ""})   # needs no account

    def test_bridge_port_refused(self):
        with self.assertRaises(SystemExit):
            self.run_setup(["--name", "x"], board="bridge")

    def test_sd_file(self):
        out = Path(tempfile.mkdtemp()) / "config.json"
        subprocess.run([sys.executable, str(TOOLS / "spy.py"), "setup", "--make-sd-file", str(out), "--name", "car-1",
                        "--alert-off", "camera"], check=True, capture_output=True)
        c = json.loads(out.read_text())
        self.assertEqual(c["name"], "car-1")
        self.assertNotIn("CAMERA", c["alert"]); self.assertNotIn("FLEET", c["alert"]); self.assertIn("FLOCK", c["alert"])
        subprocess.run([sys.executable, str(TOOLS / "spy.py"), "setup", "--make-sd-file", str(out), "--ignore",
                        "AA:BB:CC:00:11:22", "--site-radius", "400"], check=True, capture_output=True)
        self.assertEqual(json.loads(out.read_text()), {"site_radius": 400, "ignore": ["aa:bb:cc:00:11:22"]})


if __name__ == "__main__":
    unittest.main()
