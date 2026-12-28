"""Offline regression checks for the packaged Fil-C driver evidence."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / "drivers"))
from run import ARTIFACTS, audit, digest, evidence, proof, symbols

logs = root / "results/drivers"


class VerificationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.entries = symbols(logs)

    def verify(self, role="client", enabled=True):
        return audit(self.folder, role, self.entries, proof, enabled)

    def copy_logs(self, role="client", enabled=True):
        source = logs if enabled else logs / "native"
        for suffix in ("serial", "debug"):
            shutil.copyfile(source / f"{role}.{suffix}", self.folder / f"{role}.{suffix}")
        # Reconstruct the accepted TB starts from the published PC list.
        # Raw .tcg files, including cancelled attempts, are build products.
        rows = (source / f"{role}.tsv").read_text().splitlines()[1:]
        lines = []
        for i, row in enumerate(rows, 1):
            order, addr, name = row.split("\t")
            pc = int(addr, 16)
            self.assertEqual((int(order), self.entries[pc]), (i, name))
            lines.append(f"Trace 0: 0x{i:x} [0/{pc:016x}/0/0]\n")
        (self.folder / f"{role}.tcg").write_text("".join(lines))
        return self.verify(role, enabled)

    def test_published_evidence(self):
        report = json.loads((logs / "verification.json").read_text())
        for enabled, group in ((True, report), (False, report["control"])):
            for role in ("client", "server"):
                self.assertEqual(self.copy_logs(role, enabled), group["guests"][role])

    def test_bad_input_preserves_report(self):
        out = self.folder / "result"
        out.mkdir()
        old = out / "verification.json"
        old.write_text("previous")
        for name in ARTIFACTS:
            if name.endswith(".symbols"):
                shutil.copyfile(logs / name, self.folder / name)
            else:
                (self.folder / name).write_bytes(b"fixture")
        with self.assertRaisesRegex(RuntimeError, "unexpected symbols"):
            with evidence(self.folder, out, smp=True):
                self.fail("wrong image accepted")
        (self.folder / "bzImage").write_bytes(b"")
        with self.assertRaisesRegex(RuntimeError, "missing or empty"):
            with evidence(self.folder, out):
                self.fail("empty image accepted")
        self.assertEqual(old.read_text(), "previous")

    def test_manifest(self):
        report = json.loads((logs / "verification.json").read_text())
        hashes = {name: h for h, name in (s.split() for s in (logs / "build.txt").read_text().splitlines())}
        self.assertEqual(set(hashes), set(ARTIFACTS))
        self.assertEqual(hashes, report["images_sha256"])
        for name, value in hashes.items():
            if (logs / name).exists():
                self.assertEqual(digest(logs / name), value)

    def test_missing_fil_c_call(self):
        self.copy_logs()
        (pc,) = [pc for pc, fn in self.entries.items() if fn.endswith("_fil_ext4_size")]
        file = self.folder / "client.tcg"
        lines = file.read_text().splitlines(True)
        lines.pop(next(i for i, line in enumerate(lines) if f"/{pc:016x}/" in line))
        file.write_text("".join(lines))
        with self.assertRaisesRegex(RuntimeError, "entry mismatch"):
            self.verify()

    def test_delivered_drop_packet(self):
        self.copy_logs("server")
        with (self.folder / "server.serial").open("a") as f:
            f.write("UDP received DROP datagram\n")
        with self.assertRaisesRegex(RuntimeError, "UDP reception control"):
            self.verify("server")

    def test_wrong_blocksize(self):
        self.copy_logs()
        file = self.folder / "client.debug"
        file.write_text(file.read_text().replace("result=4096", "result=1024", 1))
        with self.assertRaisesRegex(RuntimeError, "outcomes"):
            self.verify()

    def test_control_requires_mount(self):
        self.copy_logs(enabled=False)
        file = self.folder / "client.serial"
        file.write_text(file.read_text().replace("EXT4 vdb mounted", "EXT4 vdb denied EACCES"))
        with self.assertRaisesRegex(RuntimeError, "disk mount control"):
            self.verify(enabled=False)


if __name__ == "__main__":
    unittest.main()
