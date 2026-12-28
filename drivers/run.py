"""Run two x86 guests with only a connected Unix socket as their Ethernet link."""

import argparse
import hashlib
import json
import os
import shutil
import socket
import subprocess as sp
import tempfile
import time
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
            entries[int(pc, 16)] = fn
    return entries


def start(role, link, disks, images, out, tmp, entries, enabled, cpus=1):
    flag = "fil.io " if enabled else ""
    if cpus > 1:
        flag += "irqaffinity=0 "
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
        "exec,nochain",
        "-dfilter",
        ",".join(f"{pc:#x}+1" for pc in entries),
        "-D",
        tmp / (role + ".tcg"),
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


def pair(images, out, tmp, disks, entries, enabled, cpus=1):
    out.mkdir(parents=True, exist_ok=True)
    children = []
    left, right = socket.socketpair()
    with left, right:
        try:
            server = start("server", left, [], images, out, tmp, entries, enabled, cpus)
            children.append(server)
            left.close()
            until = time.monotonic() + 75
            while b"SERVER ready" not in (out / "server.serial").read_bytes():
                check(
                    server.poll() is None and time.monotonic() < until,
                    "server failed to start, see server.serial and server.debug",
                )
                time.sleep(0.1)
            client = start("client", right, disks, images, out, tmp, entries, enabled, cpus)
            children.append(client)
            right.close()
            check(client.wait(timeout=100) == 0, "client QEMU exit")
            check(
                b"PASS client" in (out / "client.serial").read_bytes(),
                "client failure, see client.serial and client.debug",
            )
            check(server.wait(timeout=10) == 0, "server QEMU exit")
        finally:
            for proc in children:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
            for role in ["server", "client"]:
                tcg = tmp / (role + ".tcg")
                if tcg.exists():
                    (out / (role + ".tcg")).write_bytes(tcg.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images", type=Path, default=root / "results/drivers")
    parser.add_argument("--out", type=Path, default=root / "results/drivers")
    args = parser.parse_args()
    images, out = args.images.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(exist_ok=True)
    (out / "verification.json").unlink(missing_ok=True)
    config = work / "local/etc/mke2fs.conf"
    if config.exists():
        os.environ["MKE2FS_CONFIG"] = str(config)
    entries = symbols(images)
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
            "images_sha256": {
                f: digest(images / f)
                for f in ("bzImage", "initramfs.cpio.gz", "kernel.config", "fil-boot.elf")
            },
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
