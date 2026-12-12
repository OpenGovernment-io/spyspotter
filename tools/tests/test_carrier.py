"""Carrier board design checks (hardware/pcb/carrier/carrier.py): the netlist agrees with the firmware's pin
plan, the electrical rules hold on every build, and the floorplan fits. Pure Python.
Run: python -m unittest discover -s tools/tests"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hardware" / "pcb" / "carrier"))
import carrier as B  # noqa: E402


def ref(r):
    return next(p for p in B.PARTS if p["ref"] == r)


class Carrier(unittest.TestCase):
    def setUp(self):
        self.parts, self.plan = copy.deepcopy(B.PARTS), copy.deepcopy(B.FLOORPLAN)

    def tearDown(self):
        B.PARTS[:], B.FLOORPLAN = self.parts, self.plan

    def test_design_passes(self):
        self.assertEqual(B.check_all(), [])

    def test_firmware_pins_are_read(self):
        s = B.fw_pins(B.ROOT / "firmware/src/scanner/pins.h", {"TIER_SWEEP"})
        self.assertEqual((s["PIN_CC1101_CS"], s["PIN_SD_CS"], len(s)), ("D2", "D3", 11))
        self.assertNotIn("PIN_BUZZER", s)
        p = B.fw_pins(B.ROOT / "firmware/src/scanner/pins.h", {"TIER_PRO"})
        self.assertEqual(p["PIN_LEDS"], "D2")
        b = B.fw_pins(B.ROOT / "firmware/src/bridge/main.cpp", {"TIER_SWEEP"}, stop="HardwareSerial")
        self.assertEqual((b["PIN_RF_PWR"], b["PIN_SWEEP_BTN"], len(b)), ("D8", "D9", 11))

    def test_a_moved_pin_is_caught(self):
        u1 = ref("U1")["pins"]
        u1["D8"], u1["D9"] = u1["D9"], u1["D8"]
        self.assertTrue(any("PIN_SPI_SCK" in m for m in B.check_nets("sweep")))

    def test_receive_only(self):
        ref("J4")["pins"]["3"] = "C3_D0"            # CC1101 GDO0 wired to a GPIO
        self.assertTrue(any("hard rule 1" in m for m in B.check_nets("sweep")))

    def test_rails_and_levels(self):
        ref("R5")["pins"]["2"] = "3V3_C5"           # C3 strapping pull-up on the scanner's rail
        bad = B.check_nets("pro")
        self.assertTrue(any("other board's rail" in m for m in bad) and any("U2.D8" in m for m in bad))
        ref("R24")["pins"]["2"] = "RF_VOUT_RAW"     # divider bypassed: 4.9 V on the ADC
        ref("U8")["pins"]["AIN1"] = "RF_VOUT_RAW"
        self.assertTrue(any("U8.AIN1" in m and "3.3 V" in m for m in B.check_nets("sweep")))

    def test_pro_leaves_nothing_floating(self):
        ref("MK1")["fit"] = "all"                   # a part fitted without the net it needs
        ref("MK1")["pins"]["LR"] = "MIC_LR"
        self.assertTrue(any("MK1.LR floats" in m for m in B.check_nets("pro")))
        ref("U8")["pins"]["AIN1"] = "A1_ALONE"      # an ADC input with nothing on it
        self.assertTrue(any("U8.AIN1 floats" in m for m in B.check_nets("pro")))

    def test_floorplan_overlap_is_caught(self):
        B.FLOORPLAN["main"].append(("extra", "part", "top", 20, 10, 30, 30))
        self.assertTrue(any("extra" in m for m in B.check_floorplan()))

    def test_lens_hole_lines_up(self):
        holes = [[it[3:] for it in B.FLOORPLAN[b] if it[0] == "lens sight hole"] for b in ("main", "face")]
        self.assertEqual(holes[0], holes[1])


if __name__ == "__main__":
    unittest.main()
