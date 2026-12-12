"""Hash-chained and sealed logs (tools/seclog.py, spy verify / open).
Run: python -m unittest discover -s tools/tests"""
import base64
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
import seclog  # noqa: E402
import ssdf  # noqa: E402

try:
    from nacl.public import PrivateKey
    from nacl.signing import SigningKey
except ImportError:                                   # pynacl is in tools/requirements.txt
    PrivateKey = None

SEED = bytes(range(32))                               # the sample device's throwaway key (make_sample.py)


def lines():
    return SAMPLE.read_text(encoding="utf-8").splitlines()


@unittest.skipIf(PrivateKey is None, "pynacl not installed")
class Chain(unittest.TestCase):
    def one(self, ls):
        rep = seclog.verify(ls)
        self.assertEqual(list(rep), ["det-01"])
        return rep["det-01"]

    def test_sample_verifies(self):
        d = self.one(lines())
        self.assertTrue(d["ok"], d["problems"])
        self.assertEqual((d["records"], d["chained"], d["start"], d["anchors"]), (106, 106, "genesis", 2))
        self.assertEqual(d["anchored_to"], 106); self.assertEqual(d["after_anchor"], 0)
        self.assertEqual(d["keys"], [base64.b64encode(bytes(SigningKey(SEED).verify_key)).decode()])

    def test_fixed_vectors(self):
        # The firmware (lib/common/seclog.h, host test tools/test_seclog.cpp) must produce exactly these.
        self.assertEqual(seclog.line_hash('{"a":1}'), "AVq9f1zFei3ZS3WQ8ErYCEJzkF7jPsXOvq5iJ2qX+GI=")
        self.assertEqual(seclog.line_hash('{"a":1}\r\n'), seclog.line_hash(b'{"a":1}'))
        self.assertEqual(seclog.anchor_message("det-01", 7, "abc"), b"SSDF-ANCHOR1|det-01|7|abc")
        sig = SigningKey(SEED).sign(seclog.anchor_message("det-01", 7, "")).signature
        self.assertEqual(base64.b64encode(sig).decode(), ANCHOR_SIG)
        sealed = seclog.seal_lines(['{"a":1}'], bytes(PrivateKey(bytes(range(32, 64))).public_key), bytes(range(64, 96)))
        self.assertEqual(sealed, SEALED)

    def test_edit_is_caught(self):
        ls = lines()
        ls[40] = ls[40].replace("-72.9", "-72.8", 1)
        d = self.one(ls)
        self.assertFalse(d["ok"]); self.assertIn("chain broken at record 42", d["problems"][0])
        self.assertEqual(d["anchored_to"], 106)                # the last anchor still vouches for what follows the break

    def test_removed_and_inserted(self):
        ls = lines(); del ls[10]
        self.assertIn("chain broken at record 12", self.one(ls)["problems"][0])
        ls = lines(); r = json.loads(ls[5]); del r["chain"]; r["seq"] = 999
        ls.insert(6, json.dumps(r))
        probs = self.one(ls)["problems"]
        self.assertTrue(any("no chain link" in p for p in probs)); self.assertTrue(any("chain broken" in p for p in probs))

    def test_cut_ends(self):
        d = self.one(lines()[20:])                            # start missing: said so, not an error
        self.assertTrue(d["ok"]); self.assertEqual(d["start"], 21)
        d = self.one(lines()[:50])                            # end missing: only signed up to the first anchor
        self.assertTrue(d["ok"]); self.assertEqual(d["anchored_to"], 2); self.assertEqual(d["after_anchor"], 48)

    def test_forged_anchor(self):
        recs = [json.loads(l) for l in lines()]
        for r in recs:
            r.pop("chain")
        recs[30]["label"] = "Edited"
        forged = seclog.chain_records(recs, SigningKey(bytes(32)))   # re-chained and re-signed with another key
        d = self.one(forged)
        self.assertTrue(d["ok"])                              # internally consistent...
        self.assertNotEqual(d["keys"], self.one(lines())["keys"])   # ...but not the device's key: compare keys
        bad = lines(); r = json.loads(bad[1]); r["chain"]["sig"] = base64.b64encode(bytes(64)).decode()
        bad[1] = json.dumps(r, separators=(",", ":"))
        self.assertTrue(any("signature is not valid" in p for p in self.one(bad)["problems"]))

    def test_old_logs_have_nothing_to_check(self):
        recs = []
        for l in lines()[:5]:
            r = json.loads(l); r.pop("chain"); recs.append(json.dumps(r))
        d = self.one(recs)
        self.assertTrue(d["ok"]); self.assertEqual(d["chained"], 0)

    def test_schema_knows_chain(self):
        r = json.loads(lines()[1])
        self.assertEqual(ssdf.validate(r), [])
        self.assertIn("sig", r["chain"])
        self.assertTrue(ssdf.validate({**r, "chain": {"prev": "not base64"}}))
        self.assertTrue(ssdf.validate({**r, "chain": {}}))


@unittest.skipIf(PrivateKey is None, "pynacl not installed")
class Sealed(unittest.TestCase):
    def test_round_trip(self):
        owner = PrivateKey.generate()
        ls = lines()
        sealed = seclog.seal_lines(ls[:60], bytes(owner.public_key)) + seclog.seal_lines(ls[60:], bytes(owner.public_key), start=0)
        text = "\n".join(sealed)
        for leak in ("b4:1e:52", "41.3", "det-01", "FLOCK"):
            self.assertNotIn(leak, text)
        out, st = seclog.open_sealed(sealed, bytes(owner))
        self.assertEqual(out, ls); self.assertEqual(st, {"sealed": 106, "failed": 0, "plain": 0})
        self.assertTrue(seclog.verify(out)["det-01"]["ok"])   # the chain is over the plain lines
        out, st = seclog.open_sealed(sealed, bytes(PrivateKey.generate()))
        self.assertEqual((out, st["failed"]), ([], 106))       # someone else's key opens nothing
        mixed, st = seclog.open_sealed(ls[:3] + sealed[:4], bytes(owner))
        self.assertEqual(st, {"sealed": 3, "failed": 0, "plain": 3})

    def test_cli(self):
        home, tmp = tempfile.mkdtemp(), Path(tempfile.mkdtemp())
        env = {"SPY_HOME": home, "HOME": home, "USERPROFILE": home, "PATH": "/usr/bin:/bin",
               "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        run = lambda *a: subprocess.run([sys.executable, str(TOOLS / "spy.py"), *a], capture_output=True, text=True, env=env)
        p = run("verify", str(SAMPLE))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr); self.assertIn("signed up to record 106", p.stdout)
        bad = tmp / "bad.jsonl"; ls = lines(); ls[40] = ls[40].replace("-72.9", "-72.8", 1); bad.write_text("\n".join(ls) + "\n")
        p = run("verify", str(bad)); self.assertEqual(p.returncode, 1); self.assertIn("PROBLEM", p.stdout)
        self.assertEqual(run("verify", str(SAMPLE), "--key", base64.b64encode(bytes(32)).decode()).returncode, 1)

        self.assertEqual(run("keygen").returncode, 0)
        pk = bytes(PrivateKey((Path(home) / "private.key").read_bytes()).public_key)
        sealed = tmp / "log.jsonl"; sealed.write_text("\n".join(seclog.seal_lines(lines(), pk)) + "\n")
        self.assertEqual(run("validate", str(sealed)).returncode, 0)          # looks empty, not broken
        self.assertNotEqual(run("verify", str(sealed)).returncode, 0)         # says: open it first
        p = run("open", str(sealed), "-o", str(tmp / "plain.jsonl"))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((tmp / "plain.jsonl").read_text(encoding="utf-8").splitlines(), lines())
        self.assertEqual(run("verify", str(tmp / "plain.jsonl")).returncode, 0)
        self.assertNotEqual(run("open", str(SAMPLE)).returncode, 0)           # nothing sealed in it


ANCHOR_SIG = "Bss5Y2Sq0zHQgW4cCHNkkX9LVrWv3PiKV+CZ3YZvMJZtiEuIqSHv67elK/Zsq8eYmzfCw3QaQV+aSbXAfg0XCg=="
SEALED = ["#SEAL1 eaYx7t4b+cmPEgMs3q3Q56B5OY/HhriMyEbsia+FpRo=",
          "#E 0 6aTtjIwNxuZOodp96Vf0aryzYdgaPsE="]

if __name__ == "__main__":
    unittest.main()
