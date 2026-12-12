"""spy dump: reads a multi-MB flash log in odd-sized pieces, keeps records whole, skips other lines.
Run: python -m unittest discover -s tools/tests"""
import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import spy  # noqa: E402


class FakeSerial:
    """Answers 'dump' with the given bytes, handed out in pieces that cut lines anywhere."""
    def __init__(self, reply, piece=997):
        self.reply, self.piece, self.pos, self.asked, self.timeout = reply, piece, 0, False, 1

    def reset_input_buffer(self): pass

    def write(self, b):
        self.asked = b == b"dump\n"

    @property
    def in_waiting(self):
        return min(self.piece, len(self.reply) - self.pos) if self.asked else 0

    def read(self, n):
        if not self.asked or self.pos >= len(self.reply):
            return b""
        out = self.reply[self.pos:self.pos + min(n, self.piece)]; self.pos += len(out); return out


def run(reply, **kw):
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "dump.jsonl"
        a = argparse.Namespace(port="COM9", out=str(out), timeout=kw.get("timeout", 0.3), import_=False)
        with mock.patch.object(spy, "_serial", lambda port: FakeSerial(reply)), mock.patch.object(spy.time, "sleep"):
            spy.cmd_dump(a)
        return out.read_text(encoding="utf-8").splitlines()


class Dump(unittest.TestCase):
    def test_big_log_in_pieces(self):
        recs = [json.dumps({"ssdf": "1.5", "seq": i, "category": "DEVICE", "pad": "x" * 400}) for i in range(10000)]
        reply = (b"#ALERT FLOCK before\r\n#BEGIN-DUMP\r\n" + "\n".join(recs).encode() + b"\n#SEAL1 abc\n#E 1 zz\n"
                 b"#ALERT FLOCK in the middle\n#END-DUMP\r\n{\"seq\":-1}\n")
        self.assertGreater(len(reply), 4_000_000)
        lines = run(reply)
        self.assertEqual(lines[:-2], recs)                     # every record, whole, in order
        self.assertEqual(lines[-2:], ["#SEAL1 abc", "#E 1 zz"])

    def test_no_reply(self):
        with self.assertRaises(SystemExit) as e:
            run(b"")
        self.assertIn("No reply", str(e.exception))

    def test_cut_off(self):                                     # no end mark: keeps what came, says so
        lines = run(b"#BEGIN-DUMP\n{\"seq\":1}\n{\"seq\":2}\n{\"se")
        self.assertEqual(lines, ['{"seq":1}', '{"seq":2}'])


if __name__ == "__main__":
    unittest.main()
