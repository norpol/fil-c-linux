"""Correlate TCG entry points, payload verdicts and native guest observations."""

import re
from collections import Counter


def check(valid, msg):
    if not valid:
        raise RuntimeError(msg)


def execution(out, role, entries):
    """Match only filtered TB starts. Discount attempted blocks interrupted before execution."""
    pcs = []
    for line in (out / f"{role}.tcg").read_text().splitlines():
        if line.startswith("Stopped execution of TB chain before "):
            pc = int(re.search(r"\[([0-9a-f]+)\]", line)[1], 16)
            check(pcs and pcs.pop() == pc, "unmatched interrupted block")
            continue
        match = re.match(r"Trace 0: \S+ \[[0-9a-f]+/([0-9a-f]+)/", line)
        check(match, "unexpected TCG output: " + line)
        pcs.append(int(match[1], 16))
    trace = [entries[pc] for pc in pcs]
    (out / f"{role}.tsv").write_text(
        "order\tpc\tentry\n"
        + "".join(f"{i}\t{pc:#x}\t{entries[pc]}\n" for i, pc in enumerate(pcs, 1))
    )
    return trace


def audit(out, role, entries, proof, enabled):
    trace = execution(out, role, entries)
    serial = (out / f"{role}.serial").read_text()
    debug = (out / f"{role}.debug").read_text().splitlines()
    for bad in ("FAIL", "Kernel panic", "BUG:", "WARNING:", "Oops:"):
        check(bad not in serial, f"{role} {bad}")
    check(
        "reboot: Restarting system" in serial and f"PASS {role}" in serial, f"{role} clean reboot"
    )
    check((" fil.io " in serial) == enabled, f"{role} cmdline")
    if role == "client":
        check("EXT4 vda write fsync remount read OK" in serial, "file remount")
        check(("EXT4 vdb mounted" in serial) != enabled, "denied disk mount control")
    else:
        check(("UDP received DROP datagram" in serial) != enabled, "UDP reception control")
    if not enabled:
        check(debug == ["x86_64_start_reservations", "native start_kernel"], "native bootstrap")
        check(trace[:2] == ["fil_early", "start_kernel"], "native start")
        check(
            "virtnet_poll" in trace
            and trace.count("ext4_fill_super") == (3 if role == "client" else 0),
            "native I/O",
        )
        check(
            set(trace[2:]) <= {"virtnet_poll", "ext4_fill_super"},
            "unexpected Fil-C entry in control",
        )
        return {"entries": dict(Counter(trace)), "clean_reboot": True}
    check(
        debug[:4]
        == [
            "x86_64_start_reservations",
            "Fil-C CPL=0 boot runtime ready; cycles=3 reclaimed=2",
            "returned from Fil-C before start_kernel",
            "native start_kernel",
        ],
        f"{role} bootstrap",
    )
    bridge = ["fil_io_call", "fil_borrow", "fil_service", "service_main"]
    boot = ["fil_early", *bridge, "start_kernel"]
    check(trace[: len(boot)] == boot, f"{role} native return")
    expected = []
    if role == "client":
        check(
            "EXT4 vdb denied EACCES" in serial,
            "ext4 guest assertions",
        )
        check(
            serial.count("FIL ext4 vda blocksize=4096") == 2
            and serial.count("FIL ext4 vdb blocksize=0") == 1,
            "native ext4 checks",
        )
        expected.extend(("ext4", 1024, result) for result in (0, 4096, 4096))
    else:
        check("FIL virtio-net rx denied bytes=60" in serial, "native packet denial")
    verdicts = []
    for line in debug[4:]:
        match = re.fullmatch(r"Fil-C (ext4|virtio-rx) bytes=(\d+) result=(\d+)", line)
        check(match, "unexpected runtime log: " + line)
        verdicts.append((match[1], int(match[2]), int(match[3])))
    # Ethernet padding and ARP retries can vary between QEMU versions.
    arp = [v for v in verdicts if v[2] == 2054]
    check(arp and all(v[0] == "virtio-rx" and 42 <= v[1] <= 60 for v in arp), "ARP")
    if role == "server":
        expected.append(("virtio-rx", 60, 0))
    expected.append(("virtio-rx", 42 + len(proof), 2048))
    check([v for v in verdicts if v[2] != 2054] == expected, f"{role} outcomes {verdicts}")
    calls = []
    for kind, _, _ in verdicts:
        fn = "fil_ext4_size" if kind == "ext4" else "fil_receive"
        (target,) = [
            name for name in entries.values() if re.fullmatch("pizlonatedFIP[0-9]+_" + fn, name)
        ]
        if kind == "ext4":
            calls.append("ext4_fill_super")
        calls.extend([*bridge, target])
    check(
        "virtnet_poll" in trace and trace.index("virtnet_poll") < trace.index(target),
        "virtio-net poll",
    )
    check(
        [name for name in trace[len(boot) :] if name != "virtnet_poll"] == calls,
        f"{role} bridge / Fil-C entry mismatch",
    )
    return {
        "entries": dict(Counter(trace)),
        "verdicts": [{"hook": kind, "bytes": n, "result": v} for kind, n, v in verdicts],
        "clean_reboot": True,
    }
