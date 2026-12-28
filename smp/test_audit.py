"""Replay the normalized evidence and check that incomplete runs fail."""

import json
import unittest
from pathlib import Path

from audit import blocks, verify_guest

out = Path(__file__).resolve().parents[1] / "results/smp"


def read(role):
    serial = (out / f"{role}.serial").read_text()
    debug = (out / f"{role}.debug").read_text()
    rows = (out / f"{role}.tsv").read_text().splitlines()[1:]
    return (serial, debug, [(int(cpu), name) for cpu, name in (r.split("\t") for r in rows)])


class SmpAudit(unittest.TestCase):
    def setUp(self):
        self.serial, self.debug, self.trace = read("client")

    def verify(self):
        return verify_guest("client", self.serial, self.debug, self.trace)

    def test_guest_counters(self):
        report = json.loads((out / "verification.json").read_text())
        for role in ("client", "server"):
            self.assertEqual(verify_guest(role, *read(role)), report["guests"][role])

    def test_missing_park(self):
        self.trace.remove((1, "fil_pause"))
        with self.assertRaisesRegex(ValueError, "cross-thread"):
            self.verify()

    def test_missing_heartbeat(self):
        self.trace = [v for v in self.trace if v != (0, "fil_heartbeat")]
        with self.assertRaisesRegex(ValueError, "hard IRQ"):
            self.verify()

    def test_no_overlap(self):
        self.trace.sort(key=lambda v: v == (0, "fil_receive"))
        with self.assertRaisesRegex(ValueError, "trace overlap"):
            self.verify()

    def test_missing_reclamation(self):
        import re

        self.serial = re.sub(r"reclaimed=\d+", "reclaimed=0", self.serial)
        with self.assertRaisesRegex(ValueError, "reclaimed count"):
            self.verify()

    def test_interleaved_tcg_retry(self):
        raw = """Trace 0: 0xa [0/111/0/0]
Trace 2: 0xb [0/222/0/0]
Stopped execution of TB chain before 0xa [111]
Trace 0: 0xa [0/111/0/0]"""
        self.assertEqual(
            blocks(raw, {0x111: "first", 0x222: "second"}), [(2, "second"), (0, "first")]
        )


if __name__ == "__main__":
    unittest.main()
