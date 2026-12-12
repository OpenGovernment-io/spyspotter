"""spy report and spy request. Run: python -m unittest discover -s tools/tests"""
import datetime as dt
import os
import re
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
import report  # noqa: E402
import ssdf  # noqa: E402

LEAKS = ("b4:1e:52", "Flock-A1B2C3", "c0:ff:ee", "det-01", "T13:", "<polyline")


class Report(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recs = ssdf.load([str(SAMPLE)])

    def test_private_report(self):
        html, s = report.build(self.recs, today="2026-11-14")
        self.assertEqual(s["records"], len(self.recs))
        self.assertEqual(s["sites"], 2)                       # the Flock camera and the acoustic sensor
        self.assertEqual(s["events"], 5)                      # tracker, Rayhunter warning, deauth, rogue AP, new Zigbee device
        for want in ("PRIVATE", "b4:1e:52:aa:bb:cc", "det-01", "<polyline", "suspected", "lead, not proof",
                     "Rayhunter hotspot"):
            self.assertIn(want, html)
        self.assertNotIn("<script", html)
        self.assertNotRegex(html, r'(src|href)\s*=')          # self-contained: nothing is fetched
        svg = html[html.index("<svg"):html.index("</svg>") + 6]
        self.assertEqual(len(ET.fromstring(svg).findall("circle")), 2)

    def test_redacted_report(self):
        html, _ = report.build(self.recs, redact=True, today="2026-11-14")
        for leak in LEAKS:
            self.assertNotIn(leak, html)
        self.assertIn("Redacted", html)
        self.assertIn("October 2026", html)
        self.assertNotRegex(html, r"2026-10-0\d")             # no day-level dates
        self.assertNotRegex(html, r"\d\.\d{5}")               # positions rounded to 4 decimals

    def test_sites_match_public_clusters(self):
        mine = {(round(s["lat"], 4), round(s["lon"], 4)) for s in report.find_sites(self.recs, min_hits=2)}
        pub = {(c["lat"], c["lon"]) for c in exporters.public_clusters(self.recs, ["FLOCK", "ACOUSTIC"])}
        self.assertEqual(mine, pub)
        self.assertEqual([s["n"] for s in report.find_sites(self.recs)], [1, 2])

    def test_no_positions(self):
        recs = [{k: v for k, v in r.items() if k != "location"} for r in self.recs]
        html, s = report.build(recs)
        self.assertEqual(s["sites"], 0)
        self.assertNotIn("<svg", html)

    def test_text_is_escaped(self):
        r = dict(next(x for x in self.recs if x["category"] == "TRACKER"), label="<img src=x onerror=1>")
        html, _ = report.build([r])
        self.assertNotIn("<img", html)


class Request(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = report.find_sites(ssdf.load([str(SAMPLE)]))[0]

    def test_generic(self):
        text = report.fill_request(self.site, "Anytown Police Department", today=dt.date(2026, 11, 4))
        self.assertTrue(text.startswith("November 4, 2026"))
        for want in ("Anytown Police Department", "October 2026", "Flock equipment", "latitude 41.3077",
                     "[YOUR STATE'S PUBLIC RECORDS LAW]", "[YOUR NAME AND CONTACT DETAILS]", "$25", "approximate"):
            self.assertIn(want, text)
        for leak in LEAKS + ("<!--", "2026-10-0"):
            self.assertNotIn(leak, text)
        self.assertIsNone(re.search(r"\$[a-z{]", text))       # every placeholder filled

    def test_state_template(self):
        text = report.fill_request(self.site, "New Haven Police Department", "A. Person", state="CT")
        self.assertIn("Connecticut Freedom of Information Act", text)
        self.assertTrue(text.rstrip().endswith("A. Person"))
        self.assertEqual(report.template_for("zz")[1], False)
        self.assertEqual(report.template_for("zz")[0].name, "records_request.md")

    def test_every_fixed_category_has_wording(self):
        self.assertEqual(set(report.REQUEST_DEVICE), set(report.FIXED))


class Cli(unittest.TestCase):
    def run_cli(self, *args):
        home = tempfile.mkdtemp()
        env = {"SPY_HOME": home, "HOME": home, "USERPROFILE": home, "PATH": "/usr/bin:/bin",
               "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        return subprocess.run([sys.executable, str(TOOLS / "spy.py"), *args], capture_output=True, text=True, env=env)

    def test_report_and_request(self):
        tmp = Path(tempfile.mkdtemp())
        p = self.run_cli("report", str(SAMPLE), "--redact", "--out", str(tmp / "r.html"))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("2 suspected sites", p.stdout)
        self.assertNotIn("b4:1e:52", (tmp / "r.html").read_text(encoding="utf-8"))

        p = self.run_cli("request", str(SAMPLE))
        self.assertIn("FLOCK", p.stdout)
        p = self.run_cli("request", str(SAMPLE), "--site", "1", "--out", str(tmp / "q.md"))
        self.assertNotEqual(p.returncode, 0)                  # the agency is the user's call
        p = self.run_cli("request", str(SAMPLE), "--site", "1", "--agency", "Anytown PD", "--state", "ct",
                         "--out", str(tmp / "q.md"))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Anytown PD", (tmp / "q.md").read_text(encoding="utf-8"))
        self.assertNotEqual(self.run_cli("request", str(SAMPLE), "--site", "9", "--agency", "x").returncode, 0)
        self.assertNotEqual(self.run_cli("report").returncode, 0)             # empty database


if __name__ == "__main__":
    unittest.main()
