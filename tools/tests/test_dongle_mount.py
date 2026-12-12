"""Dongle phone mount (hardware/case/dongle_mount.py, pure Python: no CadQuery), and that the committed STL is
the one these sizes make. Run: python -m unittest discover -s tools/tests"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hardware" / "case"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import dongle as D  # noqa: E402
import dongle_mount as M  # noqa: E402
from test_dongle_case import stl_bbox  # noqa: E402


class DongleMount(unittest.TestCase):
    def test_sizes_pass(self):
        m = M.layout()
        self.assertEqual(M.check(m), [])
        self.assertEqual(m["plate"], (66, 32, M.PLATE_T))

    def test_holds_every_lid_version(self):
        """The screw, snap and sliding cases are the same size outside, so one mount fits all three."""
        for kw in ({}, {"snap": True}, {"slide": True}):
            self.assertEqual(D.layout(**kw)["outer"], M.layout()["case"])

    def test_clips_hold_and_spare_pla(self):
        m = M.layout()
        self.assertGreater(m["catch"], m["case"][2])            # the lips sit above the case, not in it
        self.assertLess(m["strain"], M.STRAIN_MAX)
        self.assertTrue(M.check(M.layout(lip=1.5)))             # a deeper hook is refused

    def test_stl_is_current(self):
        got = stl_bbox(ROOT / "hardware/case/stl/dongle_mount.stl")
        for a, b in zip(got, M.layout()["size"]):
            self.assertAlmostEqual(a, b, delta=0.05)


if __name__ == "__main__":
    unittest.main()
