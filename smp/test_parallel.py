"""Replay all three independent MTTCG runs without QEMU or the guest binaries."""

import hashlib
import json
import re
import unittest
from pathlib import Path

from audit import blocks, replay, verify_guest

results = Path(__file__).resolve().parents[1] / "results"
out = results / "parallel"


def read(path, role):
    return (
        (path / f"{role}.serial").read_text(),
        (path / f"{role}.debug").read_text(),
        replay(path / f"{role}.trace.json"),
    )


class ParallelAudit(unittest.TestCase):
    def setUp(self):
        self.serial, self.debug, self.trace = read(out / "run-1", "client")

    def verify(self):
        return verify_guest("client", self.serial, self.debug, self.trace, True)

    def test_consecutive_runs(self):
        report = json.loads((out / "verification.json").read_text())
        self.assertEqual(report["status"], "pass")
        self.assertEqual(len(report["runs"]), 3)
        disks = set()
        for i, record in enumerate(report["runs"], 1):
            folder = out / f"run-{i}"
            for role in ("client", "server"):
                checked = verify_guest(role, *read(folder, role), True)
                self.assertEqual(checked, record["guests"][role])
            self.assertEqual(record["udp_round_trips"], 1025)
            self.assertEqual((folder / "proof.txt").read_bytes(), b"Fil-C ext4 generation 064\n")
            disk = record["ext4"]
            self.assertEqual(disk["offline_readback"], (folder / "proof.txt").read_text())
            self.assertEqual(disk["denied_before_sha256"], disk["denied_after_sha256"])
            disks.add(disk["denied_before_sha256"])
            fsck = (folder / "fsck.log").read_text()
            for label in ("FIL_OK:", "FIL_DENY:"):
                self.assertEqual(fsck.count(label), 2)
        self.assertEqual(len(disks), 3, "repeated disk input")

    def test_manifest(self):
        hashes = json.loads((out / "verification.json").read_text())["images_sha256"]
        self.assertEqual(len(hashes), 6)
        manifest = (out / "build.txt").read_text().splitlines()
        self.assertEqual({name: h for h, name in (s.split() for s in manifest)}, hashes)
        for name, value in hashes.items():
            path = results / "smp" / name
            if path.exists():
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), value, name)

    def test_no_concurrent_round(self):
        self.serial = re.sub(r"concurrent=\d+", "concurrent=0", self.serial)
        with self.assertRaisesRegex(ValueError, "no concurrent allocation"):
            self.verify()

    def test_serial_profile(self):
        self.serial = self.serial.replace("parallel=1", "parallel=0")
        with self.assertRaisesRegex(ValueError, "wrong allocation mode"):
            self.verify()

    def test_hard_irq_claimed_as_idle(self):
        # A fake hard-IRQ count can still have internally consistent counters.
        def change(match):
            return f"{match[1]}={int(match[2]) + (1 if match[1] == 'idle' else -1)}"

        before, end = self.serial.split("SMP end ")
        self.serial = before + "SMP end " + re.sub(r"(ipi|blocked|idle)=(\d+)", change, end)
        with self.assertRaisesRegex(ValueError, "published hard IRQ count"):
            self.verify()

    def test_missing_nested_refusal(self):
        self.serial = re.sub(r"blocked=\d+", "blocked=0", self.serial)
        with self.assertRaisesRegex(ValueError, "nested entry"):
            self.verify()

    def test_no_io_overlap(self):
        self.serial = re.sub(r"overlap=\d+", "overlap=0", self.serial)
        with self.assertRaisesRegex(ValueError, "both I/O"):
            self.verify()

    def test_hotplug_not_checked(self):
        self.serial = self.serial.replace("rejected EBUSY", "accepted")
        with self.assertRaisesRegex(ValueError, "hotplug"):
            self.verify()

    def test_stale_udp_generation(self):
        self.serial = self.serial.replace("generation=064", "generation=063")
        with self.assertRaisesRegex(ValueError, "last UDP"):
            self.verify()

    def test_missing_pause(self):
        self.trace.remove((1, "fil_pause"))
        with self.assertRaisesRegex(ValueError, "owner phase"):
            self.verify()

    def test_reordered_resume(self):
        idx = self.trace.index((0, "fil_consume"))
        self.trace[idx - 1], self.trace[idx] = self.trace[idx], self.trace[idx - 1]
        with self.assertRaisesRegex(ValueError, "owner phase"):
            self.verify()

    def test_missing_scan(self):
        self.trace.remove((2, "collect"))
        with self.assertRaisesRegex(ValueError, "bridge order"):
            self.verify()

    def test_duplicate_bridge(self):
        idx = self.trace.index((1, "fil_publish"))
        self.trace.insert(idx, (1, "fil_smp_call"))
        with self.assertRaisesRegex(ValueError, "owner phase"):
            self.verify()

    def test_cross_thread_cancellation(self):
        raw = "Trace 0: 0xa [0/111/0/0]\nTrace 1: 0xa [0/111/0/0]\n"
        with self.assertRaisesRegex(ValueError, "mixed vCPUs"):
            blocks(raw, {0x111: "collect"}, 0)

    def test_nonlocal_cancellation(self):
        raw = ("Trace 1: 0xa [0/111/0/0]\nTrace 1: 0xb [0/111/0/0]\n"
               "Stopped execution of TB chain before 0xa [111]\n")
        with self.assertRaisesRegex(ValueError, "unmatched thread"):
            blocks(raw, {0x111: "collect"}, 1)

    def test_retry(self):
        line = "Trace 1: 0xa [0/111/0/0]\n"
        raw = line + "Stopped execution of TB chain before 0xa [111]\n" + line
        self.assertEqual(blocks(raw, {0x111: "collect"}, 1), [(1, "collect")])


if __name__ == "__main__":
    unittest.main()
