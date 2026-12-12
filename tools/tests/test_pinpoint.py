"""spy pinpoint: camera position from signal strength along a synthetic track. Run: python -m unittest discover -s tools/tests"""
import json
import math
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import exporters  # noqa: E402
import pinpoint  # noqa: E402
import ssdf  # noqa: E402

ORIGIN = (41.3080, -72.9250)
CAMERA = (41.3090, -72.9238)         # ~130 m from ORIGIN, on a corner
P1, N = -30.0, 2.7


def _rec(i, lat, lon, rssi, mac="b4:1e:52:00:00:01", cat="FLOCK", day=1, acc=3):
    return {"ssdf": "1.4", "device": {"id": "det-01", "tier": "pro", "firmware": "0.10.0"}, "seq": i + 1,
            "time": f"2026-10-{day:02d}T12:{i // 60 % 60:02d}:{i % 60:02d}Z",
            "location": {"lat": lat, "lon": lon, "accuracy_m": acc}, "sensor": "wifi", "category": cat,
            "signal": {"rssi_dbm": rssi}, "target": {"mac": mac}}


def _drive(path, camera=CAMERA, noise=3.0, seed=1, **kw):
    """Records along path [(lat, lon)], signal from the model plus Gaussian fading."""
    rnd = random.Random(seed)
    out = []
    for i, p in enumerate(path):
        d = math.sqrt(exporters.haversine_m(p, camera) ** 2 + pinpoint.HEIGHT_M ** 2)
        out.append(_rec(i, p[0], p[1], round(P1 - 10 * N * math.log10(d) + rnd.gauss(0, noise)), **kw))
    return out


def _line(a, b, k):
    return [(a[0] + (b[0] - a[0]) * t / (k - 1), a[1] + (b[1] - a[1]) * t / (k - 1)) for t in range(k)]


# Two streets meeting near the camera (an L), plus a pass on a third street another day.
EAST = _line((41.3085, -72.9275), (41.3085, -72.9225), 8)          # 55 m south of the camera
NORTH = _line((41.3070, -72.9232), (41.3110, -72.9232), 8)        # 50 m east of the camera


class Fit(unittest.TestCase):
    def test_two_streets_find_the_camera(self):
        res = pinpoint.pinpoint(_drive(EAST + NORTH))
        self.assertEqual(len(res), 1)
        r = res[0]
        self.assertNotIn("skipped", r)
        err = exporters.haversine_m((r["lat"], r["lon"]), CAMERA)
        self.assertLess(err, 30, r)
        self.assertLessEqual(err, r["radius_m"], "the true spot must be inside the stated radius")
        self.assertEqual(r["geometry"], "area")
        self.assertFalse(r["open"])
        self.assertAlmostEqual(r["p1_dbm"], P1, delta=6)

    def test_many_noisy_runs_stay_inside_the_radius(self):
        inside = 0
        for seed in range(20):
            r = pinpoint.pinpoint(_drive(EAST + NORTH, noise=5.0, seed=seed))[0]
            inside += exporters.haversine_m((r["lat"], r["lon"]), CAMERA) <= r["radius_m"]
        self.assertGreaterEqual(inside, 17, "the radius should cover the truth in most runs (~95 %)")

    def test_outlier_does_not_drag_it(self):
        recs = _drive(EAST + NORTH, noise=1.0)
        recs[0]["signal"]["rssi_dbm"] = -35      # a reflection: far away but loud
        r = pinpoint.pinpoint(recs)[0]
        self.assertLess(exporters.haversine_m((r["lat"], r["lon"]), CAMERA), 30)

    def test_straight_pass_is_flagged(self):
        r = pinpoint.pinpoint(_drive(EAST))[0]
        self.assertEqual(r["geometry"], "line")
        self.assertTrue(any("side of the road" in n for n in pinpoint.notes(r)))
        # along the road it is still right: the camera's east-west position
        self.assertLess(abs(r["lon"] - CAMERA[1]) * 111320 * math.cos(math.radians(CAMERA[0])), 30)

    def test_camera_off_to_one_side_is_open(self):
        far = (41.3200, -72.9238)                # 1.3 km north of a short east-west pass
        r = pinpoint.pinpoint(_drive(_line((41.3085, -72.9245), (41.3085, -72.9230), 6), camera=far, noise=4))[0]
        self.assertTrue(r["open"] or r["radius_m"] > 200, r)


class Inputs(unittest.TestCase):
    def test_too_few_samples_fall_back_to_strongest(self):
        recs = _drive(EAST[:3])
        r = pinpoint.pinpoint(recs)[0]
        self.assertIn("need 4", r["skipped"])
        best = max(recs, key=ssdf.rssi)
        self.assertEqual((r["lat"], r["lon"]), ssdf.latlon(best))

    def test_devices_are_kept_apart(self):
        a = _drive(EAST + NORTH)
        other = (41.3100, -72.9250)              # inside the L too, ~150 m from the first
        b = _drive(EAST + NORTH, camera=other, mac="b4:1e:52:00:00:02", seed=2)
        res = pinpoint.pinpoint(a + b)
        self.assertEqual({r["mac"] for r in res}, {"b4:1e:52:00:00:01", "b4:1e:52:00:00:02"})
        for r in res:
            truth = CAMERA if r["mac"].endswith("01") else other
            self.assertLessEqual(exporters.haversine_m((r["lat"], r["lon"]), truth), r["radius_m"], r)

    def test_camera_outside_the_route_gets_a_wide_radius(self):
        far = (41.3070, -72.9270)                # southwest of both streets: weakly constrained
        r = pinpoint.pinpoint(_drive(EAST + NORTH, camera=far, seed=2))[0]
        err = exporters.haversine_m((r["lat"], r["lon"]), far)
        self.assertLessEqual(err, r["radius_m"], r)

    def test_passes_on_different_days_pool(self):
        recs = _drive(EAST, day=1) + _drive(NORTH, day=5, seed=3)
        r = pinpoint.pinpoint(recs)[0]
        self.assertEqual(r["days"], 2)
        self.assertEqual(r["geometry"], "area")

    def test_bad_fixes_and_missing_fields_are_ignored(self):
        recs = _drive(EAST + NORTH)
        for r in recs[:4]:
            r["location"]["accuracy_m"] = 80
        recs[5].pop("signal"); recs[6]["target"] = {}
        self.assertEqual(pinpoint.pinpoint(recs)[0]["samples"], len(recs) - 6)

    def test_only_fixed_infrastructure(self):
        with self.assertRaises(ValueError):
            pinpoint.pinpoint([], ["TRACKER"])
        self.assertEqual(pinpoint.pinpoint(_drive(EAST + NORTH, cat="CAMERA")), [])


# ---- one drive-by, logged the way the scanner logs it: an alert per 60 s cooldown and, between them, the
# position samples of firmware/lib/common/sample.h (SSDF 1.6). Constants mirror sample.h and signatures_gen.h.
GAP_S, MOVE_M, MAX_PER_PASS, COOLDOWN_S, MIN_RSSI = 2.0, 15.0, 64, 60.0, -90


def _route(legs, speed):
    """Where we are every 0.5 s (the scanner hears a camera's beacons about that often) along legs at speed m/s."""
    out = []
    for a, b in zip(legs, legs[1:]):
        k = max(1, int(exporters.haversine_m(a, b) / (speed * 0.5)))
        out += [(a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k) for i in range(k)]
    return out


def _scanner_log(track, samples=True, seed=1, noise=3.0, camera=CAMERA):
    rnd, out, last_t, last_p, n = random.Random(seed), [], None, None, 0
    for i, p in enumerate(track):
        t = i * 0.5
        d = math.sqrt(exporters.haversine_m(p, camera) ** 2 + pinpoint.HEIGHT_M ** 2)
        rssi = round(P1 - 10 * N * math.log10(d) + rnd.gauss(0, noise))
        if rssi < MIN_RSSI:
            continue                                       # the firmware drops anything fainter
        if last_t is None or t - last_t >= COOLDOWN_S:
            sample = False                                 # cooled: a full record (and an alert)
        elif samples and n < MAX_PER_PASS and t - last_t >= GAP_S and exporters.haversine_m(last_p, p) >= MOVE_M:
            sample = True; n += 1
        else:
            continue
        last_t, last_p = t, p
        r = _rec(len(out), p[0], p[1], rssi)
        r["ssdf"] = "1.6"
        if sample:
            r["sample"] = True
        out.append(r)
    return out


# 30 km/h east on a street 20 m south of the camera, then left onto a street 20 m east of it.
_DLAT, _DLON = 20 / 111320, 20 / (111320 * math.cos(math.radians(CAMERA[0])))
ONE_PASS = _route([(CAMERA[0] - _DLAT, -72.9300), (CAMERA[0] - _DLAT, CAMERA[1] + _DLON), (41.3120, CAMERA[1] + _DLON)], 8.3)


class OnePass(unittest.TestCase):
    def test_cooldown_alone_cannot_locate(self):
        for seed in range(5):
            r = pinpoint.pinpoint(_scanner_log(ONE_PASS, samples=False, seed=seed))[0]
            self.assertIn("skipped", r)                    # 1-2 records: why the samples exist

    def test_samples_locate_from_one_pass(self):
        errs, inside = [], 0
        for seed in range(10):
            recs = _scanner_log(ONE_PASS, seed=seed)
            self.assertGreaterEqual(sum(1 for x in recs if x.get("sample")), 8)
            r = pinpoint.pinpoint(recs)[0]
            self.assertNotIn("skipped", r)
            self.assertEqual(r["geometry"], "area")
            e = exporters.haversine_m((r["lat"], r["lon"]), CAMERA)
            errs.append(e); inside += e <= r["radius_m"]
        errs.sort()
        # Synthetic, -90 dBm floor included: faint far samples only get in when fading lifted them, so they read
        # too strong. Half the passes land within ~10 m, the rest 45-70 m off; the radius holds in 7 of 10.
        self.assertLess(errs[4], 15, errs)
        self.assertLess(errs[-1], 80, errs)
        self.assertGreaterEqual(inside, 6, errs)

    def test_samples_are_not_extra_hits(self):
        recs = _scanner_log(ONE_PASS)
        full = [r for r in recs if not r.get("sample")]
        self.assertTrue(all(ssdf.is_sample(r) != ssdf.is_detection(r) for r in recs))
        # clusters() (report, sites, export-public) sees the same hits with or without the samples
        self.assertEqual(exporters.clusters(recs, {"FLOCK"}, min_hits=1), exporters.clusters(full, {"FLOCK"}, min_hits=1))
        import contrib
        self.assertEqual(len(contrib.public_only(recs)[0]), len(full))   # never uploaded: they trace the route
        for r in recs:
            self.assertEqual(ssdf.validate(r), [], r)


class Cli(unittest.TestCase):
    def test_pinpoint_writes_private_geojson(self):
        with tempfile.TemporaryDirectory() as d:
            log, out = Path(d) / "log.jsonl", Path(d) / "spots.geojson"
            log.write_text("\n".join(json.dumps(r) for r in _drive(EAST + NORTH)), encoding="utf-8")
            p = subprocess.run([sys.executable, str(TOOLS / "spy.py"), "pinpoint", str(log), "-o", str(out)],
                               capture_output=True, text=True, env={**__import__("os").environ, "SPY_HOME": d})
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("PRIVATE", p.stdout)
            g = json.loads(out.read_text(encoding="utf-8"))
            self.assertTrue(g["private"])
            f = g["features"][0]
            self.assertEqual(f["properties"]["mac"], "b4:1e:52:00:00:01")
            lon, lat = f["geometry"]["coordinates"]
            self.assertLess(exporters.haversine_m((lat, lon), CAMERA), 30)

    def test_refuses_other_categories(self):
        p = subprocess.run([sys.executable, str(TOOLS / "spy.py"), "pinpoint", "--categories", "TRACKER", "x.jsonl"],
                           capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("fixed infrastructure", p.stderr)


if __name__ == "__main__":
    unittest.main()
