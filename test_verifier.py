"""Offline regression checks for the packaged Fil-C driver evidence."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / "drivers"))
from run import audit, proof, symbols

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
        for suffix in ("serial", "tcg", "debug"):
            shutil.copyfile(source / f"{role}.{suffix}", self.folder / f"{role}.{suffix}")
        self.verify(role, enabled)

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
