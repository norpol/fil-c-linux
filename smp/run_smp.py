"""Two four-vCPU guests. Audit actual TCG hook entries and both disk images."""

import argparse
import json
import os
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from audit import audit

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "drivers"))
from run import check, digest, disk, fsck, pair, proof, symbols


def verify(images, out, entries, before):
    result = {
        "status": "pass",
        "qemu": sp.check_output(["qemu-system-x86_64", "--version"], text=True).splitlines()[0],
        "link": "Unix socket pair, four vCPUs per guest, multi-threaded TCG",
        "images_sha256": {
            name: digest(images / name)
            for name in ("bzImage", "initramfs.cpio.gz", "kernel.config", "fil-boot.elf")
        },
        "ext4": {
            "e2fsck": "clean before and after",
            "denied_disk_unchanged_sha256": before,
            "offline_readback": proof.decode(),
        },
        "udp_round_trips": 128,
        "guests": {role: audit(out, role, entries) for role in ("client", "server")},
    }
    (out / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    for role, info in result["guests"].items():
        print("PASS", role, info["during_workload"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, default=root / "results/smp")
    parser.add_argument("--out", type=Path, default=root / "results/smp")
    args = parser.parse_args()
    images, out = args.images.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "verification.json").unlink(missing_ok=True)
    entries = symbols(images)
    work = root / ".work"
    work.mkdir(exist_ok=True)
    cfg = work / "local/etc/mke2fs.conf"
    if cfg.exists():
        os.environ["MKE2FS_CONFIG"] = str(cfg)
    with tempfile.TemporaryDirectory(dir=work) as folder, (out / "fsck.log").open("w") as log:
        tmp = Path(folder)
        disks = [disk(tmp, v) for v in ("FIL_OK", "FIL_DENY")]
        fsck(disks, log)
        before = digest(disks[1])
        pair(images, out, tmp, disks, entries, True, cpus=4)
        fsck(disks, log)
        check(digest(disks[1]) == before, "denied disk changed")
        data = sp.check_output(["debugfs", "-R", "cat /proof.txt", disks[0]])
        check(data == proof, "file mismatch")
        (out / "proof.txt").write_bytes(data)
        print("PASS offline disk checks")
        verify(images, out, entries, before)


if __name__ == "__main__":
    main()
