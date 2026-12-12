"""Signed signature bundles (tools/sigbundle.py, spy sigs / sigkey). The firmware side is checked by
tools/test_sigbundle.cpp against a bundle this code builds. Run: python -m unittest discover -s tools/tests"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import gen_signatures  # noqa: E402
import sigbundle  # noqa: E402

try:
    from nacl.signing import SigningKey
except ImportError:
    SigningKey = None


@unittest.skipIf(SigningKey is None, "pynacl not installed")
class Bundle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sk = SigningKey(bytes(range(32)))
        cls.pk = bytes(cls.sk.verify_key)
        cls.blob = sigbundle.build(cls.sk, 7)
        cls.t = gen_signatures.tables(json.loads(gen_signatures.SRC.read_text()))

    def test_same_rows_as_the_firmware_header(self):
        p = sigbundle.parse(self.blob, self.pk)
        self.assertEqual((p["version"], p["cats"]), (7, len(self.t["cats"])))
        for k in ("mac", "str", "u16", "u128", "range", "mfr", "svc"):
            self.assertEqual([tuple(r) for r in p["tables"][k]], [tuple(r) for r in self.t[k]], k)
        self.assertEqual(p["labels"], dict(self.t["labels"]))
        self.assertEqual(len(p["labels"]), len(json.loads(gen_signatures.SRC.read_text())["signatures"]))
        self.assertLess(len(self.blob), sigbundle.MAX_SIZE)

    def test_header_has_every_bundle_row(self):
        # one entry per signature in the generated header's LABELS table, and the version constant
        gen = (ROOT / "firmware" / "lib" / "signatures" / "signatures_gen.h").read_text()
        self.assertIn(f"static const uint32_t SIG_VERSION = {gen_signatures.version()};", gen)
        labels = gen[gen.index("static const Label LABELS[]"):]
        self.assertEqual(labels.count("\n  {"), len(self.t["labels"]))

    def test_tampering_and_wrong_key(self):
        for at in (9, 40, len(self.blob) // 2, len(self.blob) - 1):
            bad = bytearray(self.blob); bad[at] ^= 1
            with self.assertRaises(sigbundle.BadBundle):
                sigbundle.parse(bytes(bad), self.pk)
        with self.assertRaises(sigbundle.BadBundle):
            sigbundle.parse(self.blob, bytes(SigningKey(bytes(32)).verify_key))
        for bad in (self.blob[:-1], self.blob + b"\0", b"XXXX" + self.blob[4:], self.blob[:50], b""):
            with self.assertRaises(sigbundle.BadBundle):
                sigbundle.parse(bad, self.pk)
        sigbundle.parse(self.blob)                                 # without a key: structure only

    def test_chunks_reassemble(self):
        pieces = sigbundle.chunks(self.blob)
        self.assertEqual(b"".join(base64.b64decode(p) for p in pieces), self.blob)
        self.assertTrue(all(len(p) <= 1024 for p in pieces))       # fits the firmware's 2048-character command line

    def test_pinned_key_header(self):
        tmp = Path(tempfile.mkdtemp()) / "sigkey.h"
        tmp.write_text(sigbundle.key_header(self.pk))
        self.assertEqual(sigbundle.pinned_key(tmp), self.pk)
        tmp.write_text(sigbundle.key_header(bytes(32)))
        self.assertIsNone(sigbundle.pinned_key(tmp))               # all zero = nothing pinned
        self.assertIn("SIG_PUBKEY[32]", sigbundle.KEY_HEADER.read_text())
        sigbundle.pinned_key()                                     # the repo's header parses


@unittest.skipIf(SigningKey is None, "pynacl not installed")
class Cli(unittest.TestCase):
    def setUp(self):
        self.home, self.tmp = tempfile.mkdtemp(), Path(tempfile.mkdtemp())

    def run_cli(self, *args):
        env = {"SPY_HOME": self.home, "HOME": self.home, "USERPROFILE": self.home, "PATH": "/usr/bin:/bin",
               "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        return subprocess.run([sys.executable, str(TOOLS / "spy.py"), *args], capture_output=True, text=True, env=env)

    def test_key_build_info(self):
        out = self.tmp / "signatures.bin"
        self.assertNotEqual(self.run_cli("sigs", "--build", str(out)).returncode, 0)       # no key yet
        p = self.run_cli("sigkey", "--new")
        self.assertEqual(p.returncode, 0, p.stderr); self.assertIn("public key:", p.stdout)
        self.assertNotEqual(self.run_cli("sigkey", "--new").returncode, 0)                 # never silently replaced
        p = self.run_cli("sigs", "--build", str(out), "--version", "5")
        self.assertEqual(p.returncode, 0, p.stderr); self.assertIn("299 signatures, table version 5", p.stdout)
        seed = (Path(self.home) / "sigsign.key").read_bytes()
        self.assertEqual(sigbundle.parse(out.read_bytes(), bytes(SigningKey(seed).verify_key))["version"], 5)
        if sigbundle.pinned_key() != bytes(SigningKey(seed).verify_key):
            self.assertIn("WARNING", p.stdout)                                             # devices would refuse it
        p = self.run_cli("sigs", "--info", str(out))
        self.assertIn("table version 5, 299 signatures", p.stdout)
        (self.tmp / "junk.bin").write_bytes(b"not a bundle" * 20)
        self.assertNotEqual(self.run_cli("sigs", "--info", str(self.tmp / "junk.bin")).returncode, 0)

    def test_send(self):
        import contextlib, io
        import spy
        blob = sigbundle.build(SigningKey(bytes(range(32))), 9)
        f = self.tmp / "s.bin"; f.write_bytes(blob)
        got = {"size": 0, "data": b"", "ops": []}

        class Fake:
            def __init__(self, port): pass
            def send(self, obj, timeout=4.0):
                got["ops"].append(obj["op"])
                if obj["op"] == "begin": got["size"] = obj["size"]
                if obj["op"] == "data": got["data"] += base64.b64decode(obj["b64"])
                ok = obj["op"] != "end" or got["data"] == blob
                return {"cmd": "sigs", "ok": ok, "error": None if ok else "the upload is incomplete",
                        "signatures": {"version": 9 if got["data"] == blob else 1, "bundle": got["data"] == blob,
                                       "count": 300, "updates": True}}
        old = spy.DeviceLink; spy.DeviceLink = Fake
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                sys.argv = ["spy", "sigs", "--port", "X", "--send", str(f)]; spy.main()
            self.assertEqual((got["size"], got["data"]), (len(blob), blob))
            self.assertEqual((got["ops"][0], got["ops"][-1]), ("begin", "end"))
            self.assertIn("table version 9", buf.getvalue()); self.assertIn("from an update file", buf.getvalue())
            with contextlib.redirect_stdout(io.StringIO()):
                sys.argv = ["spy", "sigs", "--port", "X", "--remove"]; spy.main()
            self.assertEqual(got["ops"][-1], "remove")
        finally:
            spy.DeviceLink = old


if __name__ == "__main__":
    unittest.main()
