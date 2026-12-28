"""Boot a fresh pair of four-vCPU guests for each measured run."""

import argparse
import json
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from audit import audit

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "drivers"))
from run import check, digest, disk, evidence, fsck, pair, proof, work


def run(images, out, entries, parallel):
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as folder, (out / "fsck.log").open("w") as log:
        tmp = Path(folder)
        disks = [disk(tmp, v) for v in ("FIL_OK", "FIL_DENY")]
        fsck(disks, log)
        before = digest(disks[1])
        pair(images, out, tmp, disks, entries, True, cpus=4, parallel=parallel)
        fsck(disks, log)
        after = digest(disks[1])
        check(after == before, "denied disk changed")
        data = sp.check_output(["debugfs", "-R", "cat /proof.txt", disks[0]])
        expected = b"Fil-C ext4 generation 064\n" if parallel else proof
        check(data == expected, "file mismatch")
        (out / "proof.txt").write_bytes(data)
    guests = {role: audit(out, role, entries, parallel) for role in ("client", "server")}
    for role, info in guests.items():
        print("PASS", role, info["during_workload"], flush=True)
    return {
        "ext4": {
            "e2fsck": "clean before and after",
            "denied_before_sha256": before,
            "denied_after_sha256": after,
            "offline_readback": data.decode(),
        },
        "udp_round_trips": 1025 if parallel else 128,
        "guests": guests,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, default=root / "results/smp")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--parallel", action="store_true", help="overlap owner allocation grants")
    parser.add_argument("--runs", type=int, default=1, help="consecutive parallel runs")
    args = parser.parse_args()
    if args.runs < 1 or (not args.parallel and args.runs != 1):
        parser.error("use --runs with a positive count in --parallel mode")
    images = args.images.resolve()
    target = args.out or root / "results" / ("parallel" if args.parallel else "smp")
    with evidence(images, target.resolve(), smp=True) as (out, entries, hashes):
        result = {
            "status": "pass",
            "qemu": sp.check_output(["qemu-system-x86_64", "--version"], text=True).splitlines()[0],
            "link": "Unix socket pair, four vCPUs per guest, multi-threaded TCG",
            "images_sha256": hashes,
        }
        if args.parallel:
            result["runs"] = []
            for n in range(1, args.runs + 1):
                print(f"Parallel run {n}/{args.runs}", flush=True)
                result["runs"].append(run(images, out / f"run-{n}", entries, True))
        else:
            result.update(run(images, out, entries, False))
        (out / "verification.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
