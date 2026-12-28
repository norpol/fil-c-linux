"""Run two x86 guests with only a connected Unix socket as their Ethernet link."""

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess as sp
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from verify import audit, check

root = Path(__file__).resolve().parents[1]
work = root / ".work"
prefix = work / "local/usr"
proof = b"Fil-C ext4 to virtio-net via UDP\n"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def disk(tmp, label):
    path = tmp / (label + ".ext4")
    with path.open("xb") as f:
        f.truncate(32 * 1024 * 1024)
    sp.run(
        [
            "mke2fs",
            "-q",
            "-t",
            "ext4",
            "-F",
            "-b",
            "4096",
            "-L",
            label,
            "-E",
            "lazy_itable_init=0,lazy_journal_init=0",
            path,
        ],
        check=True,
    )
    return path


def fsck(paths, log):
    for path in paths:
        sp.run(["e2fsck", "-fn", path], stdout=log, stderr=sp.STDOUT, check=True)


def symbols(images):
    entries = {}
    for file in ("fil.symbols", "kernel.symbols"):
        for line in (images / file).read_text().splitlines():
            pc, _, fn = line.split()
            check(int(pc, 16) not in entries, "duplicate trace address")
            entries[int(pc, 16)] = fn
    return entries


ARTIFACTS = ("bzImage", "initramfs.cpio.gz", "kernel.config", "fil-boot.elf",
             "kernel.symbols", "fil.symbols")


def preflight(images, smp):
    for name in ARTIFACTS:
        path = images / name
        check(path.is_file() and path.stat().st_size, f"missing or empty {path}")
    entries = symbols(images)
    names = {re.sub(r"^pizlonatedFIP\d+_", "", fn) for fn in entries.values()}
    required = {"start_kernel", "virtnet_poll", "ext4_fill_super", "fil_ext4_size", "fil_receive"}
    if smp:
        required.update(("fil_smp_call", "fil_ipi", "fil_coordinator", "fil_owner_loop",
                         "fil_publish", "fil_consume", "fil_pause", "fil_heartbeat", "collect"))
    else:
        required.update(("fil_early", "fil_io_call", "fil_switch", "fil_borrow",
                         "fil_service", "service_main"))
    check(names == required and len(entries) == len(names), f"unexpected symbols {names ^ required}")
    return entries


@contextmanager
def evidence(images, out, smp=False):
    """Check inputs before touching old results. Publish the completion marker last."""
    entries = preflight(images, smp)
    hashes = {name: digest(images / name) for name in ARTIFACTS}
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{out.name}-", dir=out.parent))
    work.mkdir(exist_ok=True)
    config = work / "local/etc/mke2fs.conf"
    if config.exists():
        os.environ["MKE2FS_CONFIG"] = str(config)
    try:
        yield stage, entries, hashes
        check(all(digest(images / f) == h for f, h in hashes.items()), "guest inputs changed")
        (stage / "build.txt").write_text("".join(f"{h}  {f}\n" for f, h in hashes.items()))
        marker = stage / "verification.json"
        check(marker.is_file(), "missing verification")
        out.mkdir(parents=True, exist_ok=True)
        (out / marker.name).unlink(missing_ok=True)
        for src in list(stage.rglob("*")):
            if src.is_file() and src != marker:
                dst = out / src.relative_to(stage)
                dst.parent.mkdir(parents=True, exist_ok=True)
                src.replace(dst)
        marker.replace(out / marker.name)
    except BaseException:
        print(f"Run failed. Inspect {stage}", flush=True)
        raise
    else:
        shutil.rmtree(stage)


def start(role, link, disks, images, out, tmp, entries, enabled, cpus=1, parallel=False):
    flag = "fil.io " if enabled else ""
    if cpus > 1:
        flag += "irqaffinity=0 "
    if parallel:
        flag += "fil.parallel "
    mac = "01" if role == "client" else "02"
    cmd = [
        "qemu-system-x86_64",
        "-machine",
        "pc",
        "-accel",
        "tcg,thread=multi" if cpus > 1 else "tcg",
        "-cpu",
        "max",
        "-smp",
        str(cpus),
        "-m",
        "512M",
        "-nodefaults",
        "-no-reboot",
        "-display",
        "none",
        "-monitor",
        "none",
        "-serial",
        "stdio",
        "-debugcon",
        f"file:{out}/{role}.debug",
        "-device",
        "isa-debug-exit,iobase=0xf4,iosize=0x04",
        "-kernel",
        images / "bzImage",
        "-initrd",
        images / "initramfs.cpio.gz",
        "-append",
        f"console=ttyS0,115200 earlycon=uart,io,0x3f8,115200 panic=-1 fil.probe=filc {flag}-- {role}",
        "-netdev",
        f"socket,id=lan,fd={link.fileno()}",
        "-device",
        f"virtio-net-pci,netdev=lan,mac=52:54:00:12:34:{mac}",
        "-d",
        "exec,nochain,tid" if parallel else "exec,nochain",
        "-dfilter",
        ",".join(f"{pc:#x}+1" for pc in entries),
        "-D",
        tmp / (role + ("-%d.tcg" if parallel else ".tcg")),
    ]
    if (prefix / "share/seabios").is_dir():
        cmd.extend(["-L", prefix / "share/qemu", "-bios", prefix / "share/seabios/bios-256k.bin"])
    for i, path in enumerate(disks):
        cmd.extend(
            [
                "-drive",
                f"id=drive{i},if=none,file={path},format=raw",
                "-device",
                f"virtio-blk-pci,drive=drive{i}",
            ]
        )
    with (out / (role + ".serial")).open("wb") as serial:
        return sp.Popen(cmd, stdout=serial, stderr=sp.STDOUT, pass_fds=(link.fileno(),))


def pair(images, out, tmp, disks, entries, enabled, cpus=1, parallel=False):
    out.mkdir(parents=True, exist_ok=True)
    children = []
    left, right = socket.socketpair()
    with left, right:
        try:
            server = start("server", left, [], images, out, tmp, entries, enabled, cpus, parallel)
            children.append(server)
            left.close()
            until = time.monotonic() + 120
            while b"SERVER ready" not in (out / "server.serial").read_bytes():
                check(
                    server.poll() is None and time.monotonic() < until,
                    "server failed to start, see server.serial and server.debug",
                )
                time.sleep(0.1)
            client = start("client", right, disks, images, out, tmp, entries, enabled, cpus, parallel)
            children.append(client)
            right.close()
            check(client.wait(timeout=240) == 0, "client QEMU exit")
            check(
                b"PASS client" in (out / "client.serial").read_bytes(),
                "client failure, see client.serial and client.debug",
            )
            check(server.wait(timeout=30) == 0, "server QEMU exit")
        finally:
            for proc in children:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
            for role in ["server", "client"]:
                for tcg in tmp.glob(role + ("-*.tcg" if parallel else ".tcg")):
                    name = tcg.name
                    if parallel:
                        if not tcg.stat().st_size:
                            continue
                        with tcg.open() as stream:
                            match = re.match(r"Trace (\d+):", stream.readline())
                        check(match, f"missing CPU in {tcg}")
                        name = f"{role}-{match[1]}.tcg"
                        check(not (out / name).exists(), f"duplicate thread for {name}")
                    shutil.copyfile(tcg, out / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, default=root / "results/drivers")
    parser.add_argument("--out", type=Path, default=root / "results/drivers")
    args = parser.parse_args()
    images = args.images.resolve()
    with evidence(images, args.out.resolve()) as (out, entries, hashes):
        run(images, out, entries, hashes)


def run(images, out, entries, hashes):
    with tempfile.TemporaryDirectory(dir=work) as folder, (out / "fsck.log").open("w") as log:
        tmp = Path(folder)
        disks = [disk(tmp, label) for label in ("FIL_OK", "FIL_DENY")]
        fsck(disks, log)
        before = digest(disks[1])
        native = tmp / "native"
        native.mkdir()
        copies = [shutil.copyfile(path, native / path.name) for path in disks]
        check(all(digest(x) == digest(y) for x, y in zip(disks, copies)), "disk copies")
        pair(images, out, tmp, disks, entries, True)
        fsck(disks, log)
        after = digest(disks[1])
        check(before == after, "denied disk was modified")
        data = sp.check_output(["debugfs", "-R", "cat /proof.txt", disks[0]])
        check(data == proof, "offline readback")
        (out / "proof.txt").write_bytes(data)
        guests = {role: audit(out, role, entries, proof, True) for role in ("client", "server")}
        print("PASS Fil-C boot, ext4 and network", flush=True)
        pair(images, out / "native", native, copies, entries, False)
        fsck(copies, log)
        control = {
            role: audit(out / "native", role, entries, proof, False)
            for role in ("client", "server")
        }
        check(
            sp.check_output(["debugfs", "-R", "cat /proof.txt", copies[0]]) == proof, "native file"
        )
        report = {
            "status": "pass",
            "images_sha256": hashes,
            "qemu": sp.check_output(["qemu-system-x86_64", "--version"], text=True).splitlines()[0],
            "link": "socketpair AF_UNIX, two single-vCPU TCG guests",
            "ext4": {
                "e2fsck": "clean before and after on both images",
                "denied_before_sha256": before,
                "denied_after_sha256": after,
                "offline_readback": data.decode(),
            },
            "udp_file_bytes": len(data),
            "guests": guests,
            "control": {
                "only_cmdline_change": "omit fil.io",
                "identical_disk_inputs": True,
                "vdb_mounted": True,
                "drop_datagram_delivered": True,
                "guests": control,
            },
        }
        (out / "verification.json").write_text(json.dumps(report, indent=2) + "\n")
        print(
            "PASS all four TCG traces, mount policy, offline read, unchanged denied disk, UDP drop and echo"
        )


if __name__ == "__main__":
    main()
