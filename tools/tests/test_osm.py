"""OSM comparison and the sites.bin builder. No network: Overpass replies are fixtures.
Run: python -m unittest discover -s tools/tests"""
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
SAMPLE = TOOLS.parent / "docs" / "examples" / "sample.jsonl"
sys.path.insert(0, str(TOOLS))
import exporters  # noqa: E402
import osm  # noqa: E402
import sites  # noqa: E402
import ssdf  # noqa: E402


def overpass(*nodes):
    return {"version": 0.6, "elements": [
        {"type": "node", "id": i, "lat": lat, "lon": lon, "tags": {"man_made": "surveillance", **tags}}
        for i, (lat, lon, tags) in enumerate(nodes, 100)]}


class Parse(unittest.TestCase):
    def test_overpass_categories(self):
        got = osm.parse(overpass((41.0, -72.0, {"surveillance:type": "ALPR", "manufacturer": "Flock Safety"}),
                                 (41.1, -72.1, {"surveillance:type": "ALPR"}),
                                 (41.2, -72.2, {"surveillance:type": "gunshot_detector"}),
                                 (41.3, -72.3, {"surveillance:type": "camera"})))
        self.assertEqual([n["category"] for n in got], ["FLOCK", "ALPR", "ACOUSTIC"])   # plain cameras are skipped
        self.assertEqual(got[0], {"id": 100, "lat": 41.0, "lon": -72.0, "category": "FLOCK"})

    def test_geojson(self):
        gj = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "id": "node/7", "geometry": {"type": "Point", "coordinates": [-72.5, 41.5]},
             "properties": {"surveillance:type": "ALPR", "brand": "Flock"}}]}
        self.assertEqual(osm.parse(gj), [{"id": 7, "lat": 41.5, "lon": -72.5, "category": "FLOCK"}])
        with self.assertRaises(ValueError):
            osm.parse({"hello": 1})

    def test_query(self):
        q = osm.query((-73.1, 41.2, -72.7, 41.5))
        self.assertIn("(41.2,-73.1,41.5,-72.7)", q)          # Overpass wants south,west,north,east
        self.assertIn('"surveillance:type"', q)
        for bad in ((-72.7, 41.2, -73.1, 41.5), (0, 50, 1, 40), (0, 0, 1, 91)):
            with self.assertRaises(ValueError):
                osm.query(bad)

    def test_cache_merges(self):
        p = Path(tempfile.mkdtemp()) / "osm" / "nodes.json"
        c = osm.Cache(p)
        c.add(osm.parse(overpass((41.0, -72.0, {"surveillance:type": "ALPR"}))), "a", (0, 0, 1, 1), "2026-01-01")
        c.add(osm.parse(overpass((41.0, -72.0, {"surveillance:type": "ALPR"}),
                                 (42.0, -72.0, {"surveillance:type": "ALPR"}))), "b")
        c.save()
        again = osm.Cache(p)
        self.assertEqual(len(again), 2)                       # same node id is not counted twice
        self.assertEqual(again.fetches[0]["bbox"], [0, 0, 1, 1])
        self.assertIn("ODbL", json.loads(p.read_text())["license"])


class Mapped(unittest.TestCase):
    def test_split(self):
        cl = [{"category": "FLOCK", "lat": 41.3000, "lon": -72.9000},
              {"category": "FLOCK", "lat": 41.3100, "lon": -72.9000},
              {"category": "ACOUSTIC", "lat": 41.3200, "lon": -72.9000}]
        nodes = [{"id": 1, "category": "ALPR", "lat": 41.3002, "lon": -72.9001},      # ~24 m from the first
                 {"id": 2, "category": "ALPR", "lat": 41.3200, "lon": -72.9000}]      # right place, wrong kind
        new, mapped = osm.split_mapped(cl, nodes, within=50)
        self.assertEqual(mapped, [cl[0]])                     # an unnamed OSM ALPR counts for a Flock find
        self.assertEqual(new, cl[1:])
        self.assertEqual(osm.split_mapped(cl, nodes, within=10)[1], [])
        self.assertEqual(osm.split_mapped(cl, [], 50), (cl, []))


class Sites(unittest.TestCase):
    def test_round_trip_sorted(self):
        s = [{"lat": 41.5, "lon": -72.5, "category": "ALPR"}, {"lat": 41.1, "lon": -72.9, "category": "FLOCK"},
             {"lat": 41.1, "lon": -72.9, "category": "FLOCK"}]
        blob = sites.pack(s)
        self.assertEqual(blob[:4], b"SSK1")
        self.assertEqual(struct.unpack_from("<I", blob, 4)[0], 2)             # duplicate dropped
        self.assertEqual(len(blob), 8 + 2 * 9)
        self.assertEqual(struct.unpack_from("<iiB", blob, 8), (4110000, -7290000, ssdf.CATEGORIES.index("FLOCK")))
        got = sites.unpack(blob)
        self.assertEqual([g["lat"] for g in got], [41.1, 41.5])
        with self.assertRaises(ValueError):
            sites.unpack(blob[:-1])

    def test_only_fixed_infrastructure(self):
        with self.assertRaises(ValueError):
            sites.pack([{"lat": 1, "lon": 1, "category": "TRACKER"}])

    def test_category_index_is_firmware_bit(self):
        import re
        h = (TOOLS.parent / "firmware" / "lib" / "common" / "settings.h").read_text()
        cats = re.findall(r'"([A-Z_]+)"', h[h.index("CATS[] = {"):h.index("};", h.index("CATS[] = {"))])
        for c in ssdf.PUBLIC_ALLOWED:
            self.assertEqual(cats.index(c), ssdf.CATEGORIES.index(c))


class Cli(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.tmp = Path(tempfile.mkdtemp())

    def run_cli(self, *args):
        env = {"SPY_HOME": self.home, "HOME": self.home, "USERPROFILE": self.home, "PATH": "/usr/bin:/bin",
               "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        return subprocess.run([sys.executable, str(TOOLS / "spy.py"), *args], capture_output=True, text=True, env=env)

    def flock(self):
        return exporters.public_clusters(ssdf.load([str(SAMPLE)]), ["FLOCK"])[0]

    def test_skip_mapped_and_sites(self):
        out = self.tmp / "c.osm"
        p = self.run_cli("export-osm", str(SAMPLE), "--skip-mapped", "--out", str(out))
        self.assertNotEqual(p.returncode, 0)                                  # nothing fetched yet
        self.assertIn("osm-fetch", p.stdout + p.stderr)

        c = self.flock()
        far = self.tmp / "far.json"
        far.write_text(json.dumps(overpass((c["lat"] + 0.05, c["lon"], {"surveillance:type": "ALPR"}))))
        self.assertEqual(self.run_cli("osm-fetch", "--from", str(far)).returncode, 0)
        p = self.run_cli("export-osm", str(SAMPLE), "--skip-mapped", "--out", str(out))
        self.assertIn("1 new, 0 already mapped", p.stdout)
        self.assertEqual(len(ET.parse(out).getroot().findall("node")), 1)

        near = self.tmp / "near.json"
        near.write_text(json.dumps({"elements": [{"type": "node", "id": 5, "lat": c["lat"] + 0.0002, "lon": c["lon"],
                                                  "tags": {"surveillance:type": "ALPR"}}]}))
        self.run_cli("osm-fetch", "--from", str(near))
        p = self.run_cli("export-osm", str(SAMPLE), "--skip-mapped", "--out", str(out))
        self.assertIn("0 new, 1 already mapped", p.stdout)
        self.assertEqual(ET.parse(out).getroot().findall("node"), [])

        cams = self.tmp / "cameras.geojson"
        self.assertEqual(self.run_cli("export-public", str(SAMPLE), "--out", str(cams)).returncode, 0)
        sb = self.tmp / "sites.bin"
        p = self.run_cli("sites", "--from", str(cams), "--osm", "-o", str(sb))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("left out as already mapped", p.stdout)
        self.assertEqual(len(sites.unpack(sb.read_bytes())), 2)               # the two OSM nodes, not our duplicate
        p = self.run_cli("sites", "--from", str(cams), "-o", str(sb))
        self.assertEqual(len(sites.unpack(sb.read_bytes())), 1)

    def test_bad_bbox_sends_nothing(self):
        p = self.run_cli("osm-fetch", "--bbox", "1,2,3")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("WEST,SOUTH,EAST,NORTH", p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
