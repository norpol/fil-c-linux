"""Host collector checks. Run CC=gcc python3 tests/test_gc.py -v on x86-64 Linux.

Use a native C compiler for the collector and synthetic guest addresses.
The guest integration tests cover the actual Fil-C-generated frames.
"""

import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path


class ParkedRoots(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.binary = Path(tmp.name) / "gc-host"
        subprocess.run(
            [
                *shlex.split(os.environ.get("CC", "cc")),
                "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                "-fno-strict-aliasing", "-DFIL_SMP", "-Ismp",
                "tests/gc_host.c", "-o", cls.binary,
            ],
            cwd=root,
            check=True,
        )

    def check_case(self, name, reason=None):
        # A collector panic is fatal. Give each case a fresh heap and detect
        # accidental hangs or segmentation faults separately from rejections.
        proc = subprocess.run([self.binary, name], capture_output=True, text=True, timeout=5)
        self.assertEqual(proc.returncode, 42 if reason else 0, proc.stderr)
        if reason:
            self.assertIn("collector panic:", proc.stderr)
            self.assertIn(reason, proc.stderr)

    def test_shared_frame_root(self):
        self.check_case("shared")

    def test_shared_stack_aux_root(self):
        self.check_case("shared-aux")

    def test_rejected_states(self):
        for name, reason in {
            "wrong-lane": "addr >= low",
            "parent-cycle": "addr >= low",
            "misaligned-sp": "saved & 15",
            "stack-guard": "addr >= low",
            "bad-origin": "addr >= low",
            "inline-cycle": "depth < 64",
            "frame-overrun": "addr >= low",
            "aux-overrun": "addr >= low",
            "empty-roots": "visited",
            "active-allocator": "active_owners",
        }.items():
            with self.subTest(name=name):
                self.check_case(name, reason)


if __name__ == "__main__":
    unittest.main()
