"""Dongle case layout tests (hardware/case/dongle.py, pure Python: no CadQuery), and that the STL files in
hardware/case/stl/ are the ones this layout makes. Run: python -m unittest discover -s tools/tests"""
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hardware" / "case"))
import case as C  # noqa: E402
import dongle as D  # noqa: E402


def stl_bbox(path):
    """(x, y, z) size of an STL, binary or ASCII."""
    b = path.read_bytes()
    if b[:5] == b"solid" and b"facet normal" in b[:400]:
        pts = [tuple(map(float, l.split()[1:4])) for l in b.decode("ascii", "replace").splitlines() if l.strip().startswith("vertex")]
    else:
        n = struct.unpack_from("<I", b, 80)[0]
        pts = [struct.unpack_from("<3f", b, 84 + 50 * i + 12 + 12 * k) for i in range(n) for k in range(3)]
    return tuple(max(p[i] for p in pts) - min(p[i] for p in pts) for i in range(3))


class DongleCase(unittest.TestCase):
    def test_layout_passes(self):
        self.assertEqual(D.check(D.layout()), [])
        self.assertEqual(D.layout()["outer"], (60.0, 22.2, 14.5))

    def test_one_version_only(self):
        """The pigtail / SMA case is the only one: no stock-antenna files or options are left."""
        stl = sorted(f.name for f in (ROOT / "hardware/case/stl").glob("dongle*"))
        self.assertEqual(stl, ["dongle_base.stl", "dongle_base_slide.stl", "dongle_base_snap.stl",
                               "dongle_lid.stl", "dongle_lid_slide.stl", "dongle_lid_snap.stl", "dongle_mount.stl"])
        self.assertEqual(sorted(f.name for f in (ROOT / "hardware/case/render").glob("dongle*")),
                         ["dongle.png", "dongle_layout.png", "dongle_layout_slide.png", "dongle_layout_snap.png",
                          "dongle_mount.png", "dongle_parts.png", "dongle_slide.png", "dongle_snap.png"])
        src = (ROOT / "hardware/case/dongle.py").read_text(encoding="utf-8")
        for gone in ("--antenna", "--stock", "--sma", "ANTENNA ="):
            self.assertNotIn(gone, src)

    def test_length_fit_is_as_first_printed(self):
        """Daniel's first print was fine lengthwise: front wall gap and the posts behind the board stay put."""
        L = D.layout()
        ix = L["inner"][0]
        x0, y0, x1, y1 = L["board"]
        self.assertAlmostEqual(x0 + ix / 2, C.G)
        for c in L["bosses"][:2]:
            self.assertAlmostEqual(C.gap2d(("circ", *c, C.BOSS_R), ("rect", x0, y0, x1, y1)), D.FIT)

    def test_sides_grip_the_board(self):
        """Side to side: crush ribs whose tips stand inside the board's edge, between its edge pads."""
        bx, by = C.PARTS["xiao"]["box"]
        L = D.layout()
        self.assertAlmostEqual(L["crush_tip_y"], by / 2 - D.SQUEEZE)
        self.assertLess(L["crush_tip_y"], by / 2)                       # interference, not a gap
        self.assertEqual(len(L["crush_x"]), 3)
        first = (bx - (D.PINS - 1) * D.PIN_PITCH) / 2
        for x in L["crush_x"]:
            k = (x - L["board"][0] - first) / D.PIN_PITCH               # x.5 = midway between two pads
            self.assertAlmostEqual(k - int(k), 0.5)
        self.assertLess(L["crush_x"][0] - L["board"][0], 6)             # one near the USB end, where the plug levers
        self.assertGreater(L["crush_x"][-1] - L["board"][0], 15)        # and one near the back
        self.assertGreater(L["crush_z"][1], L["pcb_top"])               # tall enough to reach the board's edge
        self.assertLessEqual(D.CRUSH_TIP, 0.5)                          # narrow enough to give

    def test_lid_holds_the_board_down(self):
        """Up and down: beads under the lid ribs press on the board, and a pad presses on the USB socket."""
        L = D.layout()
        self.assertAlmostEqual(L["bead_rib_z"], L["pcb_top"] - D.SQUEEZE)
        self.assertAlmostEqual(L["bead_pad_z"], L["pcb_top"] + D.USB_SHELL_H - D.SQUEEZE)
        self.assertGreater(L["rib_z"], L["pcb_top"])                    # only the beads touch
        self.assertGreater(L["pad_z"], L["pcb_top"] + D.USB_SHELL_H)
        self.assertGreaterEqual(L["ribs_x"][0] - L["board"][0], D.BUTTONS)   # ribs stay behind the buttons
        p, s = L["pad"], L["shell"]                                     # the pad is over the shell, at the USB end
        self.assertTrue(s[0] < p[0] and p[2] < s[2] and s[1] < p[1] and p[3] < s[3])
        self.assertLess(p[2] - L["board"][0], D.BUTTONS)
        self.assertLess(D.PAD[2] / 2, 4.0)                              # the buttons flank the socket

    def test_squeeze_option(self):
        self.assertEqual(D.check(D.layout(squeeze=0.0)), [])
        self.assertEqual(D.check(D.layout(squeeze=0.2)), [])
        self.assertTrue(D.check(D.layout(squeeze=0.5)))
        self.assertTrue(D.check(D.layout(squeeze=-0.1)))
        self.assertAlmostEqual(D.layout(squeeze=0.2)["crush_tip_y"], C.PARTS["xiao"]["box"][1] / 2 - 0.2)
        self.assertEqual(D.layout(squeeze=0.2)["outer"], D.layout()["outer"])

    def test_fit_is_bounded(self):
        self.assertEqual(D.check(D.layout(fit=0.3)), [])
        self.assertTrue(D.check(D.layout(fit=0.0)))
        self.assertTrue(D.check(D.layout(fit=0.8)))

    def test_sma_fitting_has_room(self):
        L = D.layout()
        ix, iy, iz = L["inner"]
        self.assertGreaterEqual(iz, D.SMA_NUT[1] + 2 * C.G)
        self.assertAlmostEqual(L["sma_z"], iz / 2)
        self.assertGreaterEqual(L["coil"][2] - L["coil"][0], 15.0)

    def test_snap_fit(self):
        a, L = D.layout(), D.layout(snap=True)
        self.assertEqual(D.check(L), [])
        self.assertEqual(a["outer"], L["outer"])                        # same outside as the screw version
        self.assertEqual(L["bosses"], a["bosses"][:2])                  # middle posts stay as the board stop
        self.assertEqual(len(L["arms"]), 4)
        self.assertLess(1.5 * D.ARM_T * D.HOOK / D.ARM_L ** 2, 0.045)   # PETG can take the bend
        self.assertGreaterEqual(L["inner"][2] - L["window"][1], 1.5)    # wall left above each window
        self.assertLessEqual(L["window"][1] - L["hook_top"], D.SQUEEZE)  # no play: the lid stays down on its beads
        for x, _ in L["arms"]:
            self.assertGreater(x, L["board"][2])                        # all behind the board
        for k in ("crush_x", "pad", "ribs_x"):                          # the board is held the same way
            self.assertEqual(a[k], L[k])
        self.assertEqual(D.check(D.layout(fit=0.3, snap=True)), [])

    def test_slide_lid(self):
        """Sliding lid (for PLA): set down SLIDE back, pushed under dovetail rails, latched by a flat spring."""
        a, L = D.layout(), D.layout(slide=True)
        self.assertEqual(D.check(L), [])
        self.assertEqual(a["outer"], L["outer"])                        # same outside as the screw version
        self.assertEqual(L["bosses"], a["bosses"][:2])                  # middle posts stay as the board stop
        ix, iy, iz = L["inner"]
        self.assertAlmostEqual(L["top"], L["outer"][2] - C.FLOOR)       # the walls rise to the top of the case
        for k in ("crush_x", "pad", "bead_rib_z", "bead_pad_z"):        # the board is gripped the same way
            self.assertEqual(a[k], L[k])
        self.assertEqual(L["ribs_x"][0], a["ribs_x"][0])                # ribs still behind the buttons...
        self.assertAlmostEqual(a["ribs_x"][1] - L["ribs_x"][1], D.SLIDE)    # ...and SLIDE shorter at the back
        self.assertEqual(len(L["tongues"]), 8)
        self.assertEqual(len(L["pockets"]), 7)                          # the last tongue comes down in the open end
        for t, (p0, p1) in zip(L["tongues"], L["pockets"]):             # a pocket is where its tongue sits when set down
            self.assertLessEqual(p0, t + D.SLIDE)
            self.assertGreaterEqual(p1, t + 2 * D.SLIDE)
        for t in L["tongues"][1:]:                                      # closed: no tongue is still under a pocket
            for p0, p1 in L["pockets"]:
                self.assertLessEqual(min(t + D.SLIDE, p1) - max(t, p0), D.POCKET_E + 1e-9)
        self.assertGreaterEqual(L["tongues"][0], -ix / 2)
        self.assertLessEqual(L["tongues"][-1] + D.SLIDE, L["cap_x"] + D.POCKET_E + 1e-9)
        self.assertGreaterEqual(C.WALL - D.DOVE_IN, 0.8)                # wall left outside the undercut
        self.assertAlmostEqual(L["dove"][1] - L["dove"][0], D.DOVE)     # 45 degrees: prints without supports
        self.assertLess(1.5 * D.LATCH_T * (D.TOOTH + 0.1) / D.LATCH_L ** 2, 0.012)     # PLA can take the latch's bend
        self.assertLess(1.5 * D.LATCH_T * (D.TOOTH + 0.1) / D.LATCH_L ** 2,
                        0.25 * 1.5 * D.ARM_T * D.HOOK / D.ARM_L ** 2)   # a quarter of the snap arms' or less
        self.assertLess(L["catch_x"], L["sill_x"])                      # the tooth sits inside the sill
        self.assertGreater(L["sill_x"], ix / 2)                         # ...in the end wall, not in the SMA's space
        self.assertEqual(D.check(D.layout(fit=0.3, slide=True)), [])
        self.assertEqual(D.check(D.layout(slide=True, gap=0.25)), [])
        self.assertTrue(D.check(D.layout(slide=True, gap=0.0)))
        self.assertTrue(D.check(D.layout(slide=True, gap=0.5)))

    def test_committed_stls_match(self):
        """Printed flat: the base is the interior height + floor tall; the lid hangs its beads (or snap arms).
        Sliding lid: the base's walls go to the top, and the lid is the plate between the end walls."""
        for kind in ("", "snap", "slide"):
            L = D.layout(snap=kind == "snap", slide=kind == "slide")
            ox, oy, oz = L["outer"]
            sfx = D.suffix(L)
            self.assertEqual(sfx, "_" + kind if kind else "")
            base = stl_bbox(ROOT / "hardware/case/stl" / f"dongle_base{sfx}.stl")
            lid = stl_bbox(ROOT / "hardware/case/stl" / f"dongle_lid{sfx}.stl")
            for got, want in zip(base, (ox, oy, oz if kind == "slide" else L["inner"][2] + C.FLOOR)):
                self.assertAlmostEqual(got, want, places=2)
            low = min(L["bead_rib_z"], L["arm_z"][0]) if kind == "snap" else L["bead_rib_z"]
            lx = L["lid_x"][1] - L["lid_x"][0] if kind == "slide" else ox
            for got, want in zip(lid, (lx, oy, C.LID_T + L["inner"][2] - low)):
                self.assertAlmostEqual(got, want, places=2)


if __name__ == "__main__":
    unittest.main()
