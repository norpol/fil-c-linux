"""Correlate per-CPU QEMU TCG entries with the kernel and PID 1 checkpoints."""

import json
import re
from collections import Counter


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def blocks(raw, entries, thread_cpu=None):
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
            if thread_cpu is not None:
                require(int(cpu) == thread_cpu, "mixed vCPUs in thread log")
            live.append((int(cpu), tb, pc))
            continue
        stop = re.match(r"Stopped execution of TB chain before (\S+) \[([0-9a-f]+)\]", line)
        require(stop, "unknown TCG record")
        key = (stop[1], int(stop[2], 16))
        if thread_cpu is not None:
            require(live and live[-1][1:] == key, "unmatched thread cancellation")
            live.pop()
            continue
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


# A compact, reversible representation of the filtered entries per vCPU.
# There is no global clock in the separate TCG logs.
SYMBOLS = {
    "G": "collect", "S": "start_kernel", "O": "fil_owner_loop", "K": "fil_coordinator",
    "B": "fil_smp_call", "P": "fil_publish", "Q": "fil_pause", "C": "fil_consume",
    "I": "fil_ipi", "H": "fil_heartbeat", "V": "virtnet_poll", "R": "fil_receive",
    "E": "ext4_fill_super", "F": "fil_ext4_size",
}
CODE = {name: key for key, name in SYMBOLS.items()}


def streams(trace):
    parts = [[] for _ in range(4)]
    for cpu, name in trace:
        require(0 <= cpu < 4 and name in CODE, "unknown CPU or symbol")
        parts[cpu].append(CODE[name])
    return ["".join(part) for part in parts]


def replay(path):
    saved = json.loads(path.read_text())
    require(saved["symbols"] == SYMBOLS and len(saved["cpus"]) == 4, "trace format")
    return [(cpu, SYMBOLS[key]) for cpu, stream in enumerate(saved["cpus"]) for key in stream]


def parallel_order(trace, n, ipi):
    # B is the bridge. IRQ, network and mount entries have their own
    # non-allocating lane. Resume returns directly to a suspended poll.
    lanes = [s.replace("V", "") for s in streams(trace)]
    # ext4_fill_super may sleep before its Fil-C call. The collector
    # can run on CPU2 while the setup mount waits for block I/O.
    mounts = lanes[2].replace("BG", "").removeprefix("K")
    require(re.fullmatch(r"(?:EBF)*B?", mounts), "setup mount bridge order")
    collector = lanes[2].replace("E", "").replace("BF", "")
    require(re.fullmatch(r"K(?:BG)*B?", collector), "collector bridge order")
    scans = collector.count("G")
    require(scans >= 3 * n, "missing collection")
    require(re.fullmatch(r"(?:EBF)*", lanes[3]), "disk bridge order")
    hard_irqs = 0
    for cpu in (0, 1):
        lane = lanes[cpu]
        if cpu == 0:
            lane = lane.replace("BR", "")
        prefix = "GGGSO" if cpu == 0 else "O"
        require(lane.startswith(prefix), "owner startup")
        lane = lane[len(prefix):]
        # An idle flush has I but no BH. A real heartbeat is a bounded
        # nested rejection followed by exactly one successful bridge.
        # Reconcile the hard-IRQ count exactly at the published snapshot,
        # excluding probes that arrived during reboot.
        probes = re.findall(r"I(?:BH)?", lane)
        require(len(probes) >= (n + 1 - cpu) // 2, "missing owner probe")
        hard_irqs += probes[:(n + 1 - cpu) // 2].count("IBH")
        lane = lane.replace("IBH", "I")
        pos = 0
        rounds, phase = divmod(scans, 3)
        for i in range(rounds):
            cycle = "BPQ" + ("I" if i % 2 == cpu else "") + "BBC"
            require(lane.startswith(cycle, pos), "owner phase or IRQ order")
            pos += len(cycle)
        # Reboot can interrupt one last round, even within a bridge.
        rest = lane[pos:]
        irq = "I" if rounds % 2 == cpu else ""
        if phase == 0:
            allowed = "BPQ"
        elif phase == 1:
            allowed = "BPQ" + irq + "B"
        else:
            allowed = "BPQ" + irq + "BBC"
        require(allowed.startswith(rest), "extra owner phase")
        if phase:
            require(rest.startswith("BPQ"), "collection before park")
        if phase == 2:
            require(rest.startswith("BPQ" + irq + "B"), "missing resume")
    require(hard_irqs == ipi, "published hard IRQ count")


def verify_guest(role, serial, debug, trace, parallel=False):
    client = role == "client"
    batches, udp = (64, 1025) if parallel else (8, 128)
    if parallel:
        require(serial.count("SMP CPU1 offline rejected EBUSY") == 1, "hotplug protection")
        require(serial.count("SMP readback generation=064 UDP=1025") == 1, "last UDP generation")
    require(
        "Fil-C CPL=0 boot runtime ready; cycles=3 reclaimed=2" in debug
        and "returned from Fil-C before start_kernel\nnative start_kernel" in debug,
        "bootstrap",
    )
    require(
        "reboot: Restarting system" in serial
        and serial.splitlines().count(f"PASS {role} UDP={udp} disk_batches={batches if client else 0}") == 1,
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
        require(min(state.values()) >= 0, "negative counter")
        require([state[k] for k in ("worker0", "worker1", "collector")] == tasks, "owner changed")
        require(state["parallel"] == int(parallel), "wrong allocation mode")
        require(0 <= state["concurrent"] <= state["rounds"] * parallel, "overlap counter")
        require(state["reclaimed"] == 4 * state["rounds"], "reclaimed count")
        require(state["blocked"] == state["ipi"], "nested entry check")
        require(state["ipi"] + state["idle"] == state["rounds"], "missing IPI result")
    delta = {
        k: end[k] - begin[k]
        for k in (
            "rounds", "ipi", "blocked", "reclaimed", "rx", "softirq", "mounts",
            "overlap", "concurrent", "idle",
        )
    }
    require(min(delta.values()) >= 0, "counter regression")
    if parallel:
        require(0 < delta["concurrent"] <= delta["rounds"], "no concurrent allocation")
    require(delta["rounds"] >= 4 and delta["reclaimed"] >= 16, "GC progress during traffic")
    require(delta["ipi"] > 0 and delta["blocked"] > 0, "hard-IRQ progress")
    require(delta["rx"] >= udp and delta["softirq"] >= udp, "NAPI traffic")
    require(end["drops"] == int(not client), "packet policy")
    counts = Counter(trace)
    require(trace[:4] == [(0, "collect")] * 3 + [(0, "start_kernel")], "pre-Linux collection order")
    require(
        counts[2, "fil_coordinator"] == 1
        and counts[0, "fil_owner_loop"] == 1
        and counts[1, "fil_owner_loop"] == 1,
        "worker affinity",
    )
    n = end["rounds"]
    if parallel:
        parallel_order(trace, n, end["ipi"])
    else:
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
        require(history[: n * len(phases)] == phases * n, "cross-thread root sequence")
    for cpu in (0, 1):
        require(
            counts[cpu, "fil_heartbeat"] > 0
            and counts[cpu, "fil_ipi"] >= counts[cpu, "fil_heartbeat"],
            "hard IRQ on both owners",
        )
    beats = sum(counts[c, "fil_heartbeat"] for c in (0, 1))
    callbacks = sum(counts[c, "fil_ipi"] for c in (0, 1))
    require(beats >= end["ipi"], "missing hard IRQ calls")
    require(callbacks - beats >= end["idle"], "missing idle callbacks")
    require(counts[0, "fil_receive"] >= udp and counts[0, "virtnet_poll"] > 0, "network CPU")
    require(sum(counts[c, "fil_receive"] for c in range(4)) == end["rx"], "Fil-C receive count")
    if client:
        require(
            end["cpumask"] == 15 and end["mounts"] == 3 + 2 * batches
            and delta["mounts"] == 2 * batches, "disk activity"
        )
        require(delta["overlap"] > 0, "no GC interval with both I/O paths")
        require(
            serial.count("EXT4 vda write fsync remount read OK") == batches + 1
            and serial.count("FIL ext4 vda blocksize=4096") == 2 * (batches + 1)
            and "EXT4 vdb denied EACCES" in serial
            and "FIL ext4 vdb blocksize=0" in serial,
            "ext4 acceptance and denial",
        )
        for cpu, hits in [(3, 2 * batches), (2, 3)]:
            require(
                counts[cpu, "ext4_fill_super"] == counts[cpu, "fil_ext4_size"] == hits,
                "ext4 CPU and count",
            )
        if not parallel:
            indexes = [i for i, v in enumerate(trace) if v == (3, "fil_ext4_size")]
            span = trace[indexes[0] : indexes[-1]]
            require((0, "fil_receive") in span and (2, "collect") in span, "no trace overlap")
    else:
        require(end["mounts"] == 0 and not any(f == "fil_ext4_size" for _, f in trace), "server disk")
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


def audit(out, role, entries, parallel=False):
    if parallel:
        trace = []
        for cpu in range(4):
            path = out / f"{role}-{cpu}.tcg"
            # The diskless server can have no filtered entries on CPU3.
            if cpu == 3 and role == "server" and not path.exists():
                continue
            trace.extend(blocks(path.read_text(), entries, cpu))
        saved = {"symbols": SYMBOLS, "cpus": streams(trace)}
        (out / f"{role}.trace.json").write_text(json.dumps(saved, indent=2) + "\n")
    else:
        trace = blocks((out / f"{role}.tcg").read_text(), entries)
        (out / f"{role}.tsv").write_text(
            "cpu\tentry\n" + "".join(f"{cpu}\t{name}\n" for cpu, name in trace)
        )
    return verify_guest(
        role, (out / f"{role}.serial").read_text(), (out / f"{role}.debug").read_text(),
        trace, parallel,
    )
