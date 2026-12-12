"""Case layout tests (hardware/case/case.py, pure Python: no CadQuery). The geometry the case maker page
produces is checked against CadQuery's STLs by tools/tests/case_geom.mjs.
Run: python -m unittest discover -s tools/tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hardware" / "case"))
import case as C  # noqa: E402

VARIANTS = [(t, spk, depth, sma) for t in C.TIERS
            for spk, depth in (((20.0, 9.0),) + (C.BIG_SPEAKERS if t in ("pro", "sweep") else ()))
            for sma in (False, True)]


class Stock(unittest.TestCase):
    def test_stock_layouts_pass_and_need_no_growth(self):
        for t, spk, depth, sma in VARIANTS:
            with self.subTest(t=t, spk=spk, sma=sma):
                self.assertEqual(C.check(C.resolve(t, spk, depth, sma)), [])
                self.assertEqual(C.fit(t, spk, depth, sma), ((0.0, 0.0, 0.0), []))

    def test_overrides_equal_to_stock_change_nothing(self):
        parts = {k: {key: v for key, v in C.PARTS[k].items() if key in ("box", "d", "h", "ofs")} for k in C.SIZED}
        for t, spk, depth, sma in VARIANTS:
            a, b = C.resolve(t, spk, depth, sma), C.resolve(t, spk, depth, sma, parts)
            self.assertEqual(a["inner"], b["inner"])
            self.assertEqual([i["shape"] for i in a["items"]], [i["shape"] for i in b["items"]])


class Fit(unittest.TestCase):
    def assertFits(self, tier, parts, **kw):
        grow, probs = C.fit(tier, parts=parts, **kw)
        self.assertEqual(probs, [])
        L = C.resolve(tier, parts=parts, grow=grow, **kw)
        self.assertEqual(C.check(L), [])
        return grow, L

    def test_bigger_gps_grows_the_footprint_only(self):
        grow, L = self.assertFits("logger", {"gps": {"box": [25, 25], "h": 8}})
        self.assertGreater(grow[0] + grow[1], 0)
        self.assertEqual(grow[2], 0)
        self.assertEqual(L["inner"][2], C.TIERS["logger"]["inner"][2])

    def test_tall_part_grows_the_height(self):
        grow, L = self.assertFits("logger", {"gps": {"h": 18}})   # taller than the space under the lid
        self.assertGreater(grow[2], 0)

    def test_thick_battery_raises_the_bay(self):
        _, L = self.assertFits("logger", {"bat1000": {"h": 9}})
        self.assertGreaterEqual(L["ledge"], 9 + 1.5)
        self.assertEqual(L["inner"][2] - L["ledge"], C.TIERS["logger"]["inner"][2] - C.TIERS["logger"]["ledge"])

    def test_mini_deck_follows_the_battery(self):
        _, L = self.assertFits("mini", {"bat500": {"box": [40, 34], "h": 7}})
        self.assertEqual(L["deck"], 7)

    def test_every_tier_takes_ten_percent_bigger_parts(self):
        for t in C.TIERS:
            used = {f["p"] for plane in ("floor", "shelf", "lid") for f in C.TIERS[t][plane]} & set(C.SIZED)
            parts = {}
            for p in used:
                s = C.PARTS[p]
                parts[p] = {"box": [x * 1.1 for x in s["box"]]} if "box" in s else {"d": s["d"] * 1.1}
            with self.subTest(t=t):
                self.assertFits(t, parts)

    def test_large_speaker_with_bigger_parts(self):
        self.assertFits("sweep", {"cc1101": {"box": [33, 18]}}, speaker=40.0, speaker_depth=12.0, sma=True)

    def test_deep_speaker_raises_the_case_not_the_footprint(self):
        a, b = C.resolve("pro", 50.0, 20.0), C.resolve("pro", 50.0, 25.0)
        self.assertEqual(a["inner"][:2], b["inner"][:2])
        self.assertEqual(b["inner"][2] - a["inner"][2], 5.0)
        self.assertEqual(C.check(b), [])


class Shelf(unittest.TestCase):
    def test_shelf_is_notched_at_every_switch(self):
        for t in C.TIERS:
            L = C.resolve(t)
            n_sw = sum(w[0] == "switch" for w in L["walls"])
            self.assertEqual(len(L["notches"]), n_sw if L["ledge"] else 0)
            for (x0, y0, x1, y1) in L["notches"]:      # no shelf part sits in a notch
                for it in L["items"]:
                    if it["plane"] == "shelf":
                        self.assertGreater(C.gap2d(it["shape"], ("rect", x0, y0, x1, y1)), 0)


class Validation(unittest.TestCase):
    def test_rejects_bad_overrides(self):
        for bad in ({"nope": {"h": 1}}, {"gps": {"d": 3}}, {"gps": {"box": [1]}}, {"gps": {"h": 0}},
                    {"lens": {"d": 9}}, {"oled": {"ofs": [40, 0]}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                C.merged_parts(bad)


if __name__ == "__main__":
    unittest.main()
