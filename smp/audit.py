"""Correlate per-CPU QEMU TCG entries with the kernel and PID 1 checkpoints."""

import re
from collections import Counter


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def blocks(raw, entries):
    """Match retries using both the host TB pointer and guest PC.

    QEMU omits the CPU on a stop record. Only heap lanes coordinated by
    completions, and hooks with fixed affinity, are checked for exact order.
    """
    live = []
    for line in raw.splitlines():
        match = re.match(r"Trace (\d+): (\S+) \[[0-9a-f]+/([0-9a-f]+)/", line)
        if match:
            cpu, tb, addr = match.groups()
            pc = int(addr, 16)
            require(int(cpu) < 4 and pc in entries, "unrecognized TCG entry")
            live.append((int(cpu), tb, pc))
            continue
        stop = re.match(r"Stopped execution of TB chain before (\S+) \[([0-9a-f]+)\]", line)
        require(stop, "unknown TCG record")
        key = (stop[1], int(stop[2], 16))
        for index in range(len(live) - 1, -1, -1):
            if live[index][1:] == key:
                live.pop(index)
                break
        else:
            raise ValueError("unmatched TCG cancellation")
    return [(cpu, re.sub(r"^pizlonatedFIP\d+_", "", entries[pc])) for cpu, _, pc in live]


def snapshot(serial, stage):
    lines = re.findall(r"^SMP " + stage + r" (.*)$", serial, re.M)
    require(len(lines) == 1, "missing or repeated " + stage)
    return {
        k: int(v, 16 if k == "cpumask" else 10)
        for k, v in (field.split("=") for field in lines[0].split())
    }


def verify_guest(role, serial, debug, trace):
    client = role == "client"
    require(
        "Fil-C CPL=0 boot runtime ready; cycles=3 reclaimed=2" in debug
        and "returned from Fil-C before start_kernel\nnative start_kernel" in debug,
        "bootstrap",
    )
    require(
        "reboot: Restarting system" in serial
        and f"PASS {role} UDP=128 disk_batches={8 if client else 0}" in serial,
        "guest completion",
    )
    for bad in ("FAIL", "Kernel panic", "BUG:", "Oops:", "WARNING:", "soft lockup"):
        require(bad not in debug + serial, bad)
    begin, end = (snapshot(serial, s) for s in ("begin", "end"))
    tasks = [end[key] for key in ("worker0", "worker1", "collector")]
    require(len(set(tasks)) == 3 and min(tasks) > 2, "distinct kthreads")
    require(
        "Fil-C SMP owners=%d,%d collector=%d cross-thread roots OK" % tuple(tasks) in serial,
        "kthread registration",
    )
    for state in (begin, end):
        require(state["online"] == 4, "online CPU count")
        require(0 <= state["reclaimed"] - 4 * state["rounds"] <= 4, "reclaimed count")
        require(0 <= state["blocked"] - state["ipi"] <= 1, "nested entry check")
    delta = {
        k: end[k] - begin[k]
        for k in ("rounds", "ipi", "blocked", "reclaimed", "rx", "softirq", "mounts", "overlap")
    }
    require(delta["rounds"] >= 4 and delta["reclaimed"] >= 16, "GC progress during traffic")
    require(delta["ipi"] > 0 and delta["blocked"] > 0, "hard-IRQ progress")
    require(delta["rx"] >= 128 and delta["softirq"] >= 128, "NAPI traffic")
    require(end["drops"] == int(not client), "packet policy")
    counts = Counter(trace)
    require(trace[:4] == [(0, "collect")] * 3 + [(0, "start_kernel")], "pre-Linux collection order")
    require(
        counts[2, "fil_coordinator"] == 1
        and counts[0, "fil_owner_loop"] == 1
        and counts[1, "fil_owner_loop"] == 1,
        "worker affinity",
    )
    # Keep one complete ordered proof per collection round. The kernel threads
    # continue running after the end snapshot, up to guest shutdown.
    phases = [
        (0, "fil_publish"),
        (0, "fil_pause"),
        (1, "fil_publish"),
        (1, "fil_pause"),
        (2, "collect"),
        (2, "collect"),
        (0, "fil_consume"),
        (1, "fil_consume"),
        (2, "collect"),
    ]
    names = {f for _, f in phases}
    history = [v for v in trace[4:] if v[1] in names]
    n = end["rounds"]
    require(history[: n * len(phases)] == phases * n, "cross-thread root sequence")
    for cpu in (0, 1):
        require(
            counts[cpu, "fil_heartbeat"] > 0
            and counts[cpu, "fil_ipi"] >= counts[cpu, "fil_heartbeat"],
            "hard IRQ on both owners",
        )
    require(sum(counts[c, "fil_heartbeat"] for c in (0, 1)) >= end["ipi"], "missing hard IRQ calls")
    require(counts[0, "fil_receive"] >= 128 and counts[0, "virtnet_poll"] > 0, "network CPU")
    require(sum(counts[c, "fil_receive"] for c in range(4)) == end["rx"], "Fil-C receive count")
    if client:
        require(
            end["cpumask"] == 15 and end["mounts"] == 19 and delta["mounts"] == 16, "disk activity"
        )
        require(delta["overlap"] > 0, "no GC interval with both I/O paths")
        require(
            serial.count("EXT4 vda write fsync remount read OK") == 9
            and serial.count("FIL ext4 vda blocksize=4096") == 18
            and "EXT4 vdb denied EACCES" in serial
            and "FIL ext4 vdb blocksize=0" in serial,
            "ext4 acceptance and denial",
        )
        for cpu, hits in [(3, 16), (2, 3)]:
            require(
                counts[cpu, "ext4_fill_super"] == counts[cpu, "fil_ext4_size"] == hits,
                "ext4 CPU and count",
            )
        indexes = [i for i, v in enumerate(trace) if v == (3, "fil_ext4_size")]
        span = trace[indexes[0] : indexes[-1]]
        require((0, "fil_receive") in span and (2, "collect") in span, "no trace overlap")
    else:
        require("FIL virtio-net rx denied bytes=60" in serial, "driver packet denial")
    return {
        "begin": begin,
        "end": end,
        "during_workload": delta,
        "tcg_entries_by_cpu": {
            str(cpu): {fn: count for (c, fn), count in sorted(counts.items()) if c == cpu}
            for cpu in range(4)
        },
    }


def audit(out, role, entries):
    trace = blocks((out / f"{role}.tcg").read_text(), entries)
    (out / f"{role}.tsv").write_text(
        "cpu\tentry\n" + "".join(f"{cpu}\t{name}\n" for cpu, name in trace)
    )
    return verify_guest(
        role, (out / f"{role}.serial").read_text(), (out / f"{role}.debug").read_text(), trace
    )
