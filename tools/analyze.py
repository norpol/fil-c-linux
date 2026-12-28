"""Join the native boot, Fil-C capability tests and CPU observations."""

import csv
import json
import re
import subprocess as sp
from collections import Counter

from observe import out, symbols, work


def must(test, why):
    if not test:
        raise ValueError(why)


def write_json(name, data):
    (out / name).write_text(json.dumps(data, indent=2) + "\n")


def rows(name, columns, lines):
    with (out / name).open("w", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(columns.split())
        writer.writerows(lines)


def order(events, expected):
    pos = -1
    for name in expected.split():
        pos = events.index(name, pos + 1)


def trace():
    log = (out / "reference.serial").read_text()
    must(
        "REF pid1 userspace" in log
        and "REF module initialized" in log
        and "initcall test_module_init+" in log
        and "Kernel panic" not in log,
        "reference boot",
    )
    entries = int(re.search(r"^entries: (\d+)", log, re.M)[1])
    for key in ("overrun", "commit overrun", "dropped events"):
        must(re.search("^" + key + r": 0$", log, re.M), "lost events: " + key)
    raw = log.split("TRACE BEGIN\n")[1].split("TRACE END\n")[0]
    (out / "ftrace.txt").write_text(raw)
    events = []
    calls = []
    pending = {}
    levels = []
    module = None
    for line in raw.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        task, cpu, flags, tick, kind, detail = line.split(None, 5)
        must(cpu == "[000]", "single CPU")
        pid = int(task.rsplit("-", 1)[1])
        kind = kind[:-1]
        tick = tick[:-1]
        events.append(
            dict(id=len(events), task=task, flags=flags, time_s=tick, event=kind, detail=detail)
        )
        if kind == "initcall_level":
            levels.append(detail.split("=")[1])
        elif kind == "initcall_start":
            name = detail.split("=")[1].split("+")[0]
            key = (pid, name)
            must(key not in pending, "repeated initcall start")
            pending[key] = len(calls)
            calls.append(
                [
                    len(events) - 1,
                    "module" if module else levels[-1],
                    task,
                    flags,
                    "test_module_init" if module else name,
                    tick,
                    None,
                    None,
                ]
            )
        elif kind == "initcall_finish":
            name, ret = detail.split()
            idx = pending.pop((pid, name.split("=")[1].split("+")[0]))
            calls[idx][-2:] = [tick, int(ret.split("=")[1])]
        elif kind == "module_load":
            module = detail.strip()
    must(len(events) == entries and not pending, "incomplete trace")
    must(levels == "console early pure core postcore arch subsys fs device late".split(), "levels")
    must(
        module == "test_module" and calls[-1][1] == "module" and calls[-1][-1] == 0, "module result"
    )
    order(
        [e["event"] for e in events],
        "sched_process_fork sched_process_exec module_load initcall_finish",
    )
    forks = [
        int(e["detail"].split("child_pid=")[1])
        for e in events
        if e["event"] == "sched_process_fork"
    ]
    must(forks[:2] == [1, 2] and "filename=/init pid=1" in raw, "startup task ids")
    rows("initcalls.tsv", "event_id level task flags function start_s end_s result", calls)
    write_json("events.json", events)
    return dict(
        events=entries,
        levels=levels,
        calls=len(calls),
        by_level=dict(Counter(c[1] for c in calls)),
        nonzero={c[4]: c[-1] for c in calls if c[-1]},
        module=module,
    )


def paging(mode, steps, target):
    # QEMU x86 "info tlb" displays X for the execute-disable bit.
    regs = (out / (mode + ".registers")).read_text()
    must("CPL=0" in regs and "CS64" in regs, "expected 64-bit ring 0")
    before, after = steps[-2:]
    must(
        before["symbol"] == "fil_switch"
        and after["symbol"] == "fil_entry"
        and before["cr3"] != after["cr3"]
        and int(after["cs"], 16) % 4 == 0,
        "CR3 transition",
    )
    tables = (out / (mode + ".paging")).read_text()
    pages = {
        int(v, 16): (int(p, 16), f)
        for v, p, f in re.findall(r"^([0-9a-f]{16}): ([0-9a-f]{16}) ([-A-Z]+)$", tables, re.M)
    }
    bridge = int(before["pc"], 16)
    low = 0x40000000
    high = target & ~4095
    must(
        set(pages) == {low + 4096 * i for i in range(512) if i != 478} | {bridge, high},
        "unexpected mapped pages",
    )
    for addr, (phys, flags) in pages.items():
        must("U" not in flags, "user page")
        must(("X" not in flags) == (addr == bridge or low <= addr < low + 65536), "NX permission")
        must(("W" in flags) == (low + 131072 <= addr < low + 0x1FF000), "write permission")
        if addr in (high, bridge):
            must(phys == addr - 0xFFFFFFFF80000000, "wrong high page backing")
        else:
            must(phys == pages[low][0] + addr - low, "payload not contiguous")
    return after["cr3"]


def audit(mode, ranges, elf):
    pc_counts = Counter()
    for line in (work / (mode + ".tcg")).read_text().splitlines():
        if line.startswith("Stopped execution of TB chain before "):
            # TCG logs the attempted block before its pending-interrupt check.
            # A stopped block is retried and therefore has two Trace records.
            stopped = int(re.search(r"\[([0-9a-f]+)\]", line)[1], 16)
            must(pc_counts[stopped] > 0, "orphan stopped block")
            pc_counts[stopped] -= 1
            if not pc_counts[stopped]:
                del pc_counts[stopped]
            continue
        match = re.match(r"Trace 0: \S+ \[[0-9a-f]+/([0-9a-f]+)/", line)
        must(match, "unrecognized TCG output " + line)
        pc_counts[int(match[1], 16)] += 1
    objects = Counter()
    blocks = []
    for pc, count in pc_counts.items():
        hits = [obj for base, end, obj in ranges if base <= pc < end]
        must(len(hits) == 1, "unauthorized translated block " + hex(pc))
        objects[hits[0]] += count
        blocks.append([hex(pc), hits[0], count])
    visits = [name for name, addr in elf.items() if addr in pc_counts]
    for suffix in ("_cmdline_find_option", "_cmdline_find_option_bool"):
        must(
            any(v.startswith("pizlonatedFIP") and v.endswith(suffix) for v in visits),
            "missing Linux parser",
        )
    if mode == "bounds":
        must("filc_optimized_access_check_fail" in visits, "bounds handler")
    else:
        must(
            pc_counts[elf["collect"]] == 12 and pc_counts[elf["filc_pollcheck_slow"]] == 4,
            "collector counts",
        )
        must(
            any(v.endswith("_add") and v.startswith("pizlonatedFIP") for v in visits),
            "indirect call",
        )
    must(("fault14" in visits) == (mode == "strict"), "unexpected fault path")
    rows(mode + ".blocks.tsv", "guest_pc object executions", blocks)
    return dict(
        translated_blocks=sum(pc_counts.values()), distinct_pcs=len(blocks), by_object=dict(objects)
    )


def main():
    report = trace()
    ref = json.loads((out / "reference.steps.json").read_text())
    names = [s["symbol"] for s in ref]
    order(
        names,
        "compressed.startup_32 extract_kernel startup_64 __startup_64 x86_64_start_kernel "
        "copy_bootdata x86_64_start_reservations fil_early start_kernel setup_arch mm_core_init "
        "early_trace_init sched_init trace_init init_IRQ console_init rest_init kernel_init "
        "kernel_init_freeable driver_init free_initmem kernel_execve load_module do_init_module",
    )
    next_step = ref[names.index("fil_early") + 1]
    target = int(next_step["pc"], 16)
    must(next_step["symbol"] == "start_kernel", "native handoff")
    report["next_native_entry"] = next_step
    native = work / "build/vmlinux"
    asm = sp.check_output(["objdump", "-d", "--disassemble=start_kernel", str(native)], text=True)
    calls = re.findall(r"^\s*([0-9a-f]+):.*\bcall\s+([0-9a-f]+) <([^>]+)>", asm, re.M)
    rows("start_kernel.direct.tsv", "call_site target direct_callee", calls)
    must(calls, "start_kernel disassembly")
    report["direct_call_sites"] = len(calls)
    report["first_direct_calls"] = [c[2] for c in calls[:6]]
    ranges = []
    for line in (out / "payload.map").read_text().splitlines():
        m = re.match(r"^\s+\.text\S*\s+(0x\w+)\s+(0x\w+)\s+(\S+\.o)$", line)
        if m and int(m[2], 16):
            addr = int(m[1], 16)
            ranges.append((addr, addr + int(m[2], 16), m[3]))
    must(
        {o for _, _, o in ranges} == {"entry.o", "runtime.o", "gc.o", "workload.o", "cmdline.o"},
        "linked objects",
    )
    elf = symbols(out / "fil-boot.elf")
    must(not sp.check_output(["nm", "-u", str(out / "fil-boot.elf")]), "unresolved payload symbols")
    report["experiments"] = {}
    for mode in ("strict", "bounds", "kthread"):
        steps = json.loads((out / (mode + ".steps.json")).read_text())
        labels = [s["symbol"] for s in steps]
        debug = (out / (mode + ".debug")).read_text()
        serial = (out / (mode + ".serial")).read_text()
        must("FAIL" not in debug and "PASS Linux cmdline_find_option last=filc" in debug, "parser")
        cr3 = paging(mode, steps, target)
        reg, pid = re.search(r"CPL=0 CR3=(0x\w+) pid=(\d+)", debug).groups()
        must(int(reg, 16) == int(cr3, 16), "guest and QEMU CR3 disagreement")
        if mode == "kthread":
            order(labels, "rest_init kthreadd fil_late fil_worker fil_switch fil_entry")
            must(
                int(pid) > 2
                and f"FIL worker=fil-gc pid={pid} PF_KTHREAD=1 resumed" in serial
                and "PASS kthread collector" in debug,
                "worker",
            )
        else:
            must(
                pid == "0" and not serial and "native start_kernel" not in debug, "early execution"
            )
        if mode == "strict":
            must(
                f"#PF address={target:#018x} rip={target:#018x} error=0x0000000000000011" in debug
                and "PASS NX start_kernel" in debug,
                "incorrect first unported edge",
            )
        if mode == "bounds":
            must(
                "Fil-C access rejected at deliberate_bounds_error size=1 offset=32" in debug
                and "PASS bounds" in debug,
                "missing capability failure",
            )
        else:
            must(
                "cycles=12 polls=4 frame_marks=8 heap_edges=4 reclaimed=9 reused=6 live=0" in debug,
                "collection",
            )
        report["experiments"][mode] = dict(pid=int(pid), cr3=cr3, **audit(mode, ranges, elf))
    write_json("verification.json", report)
    print(json.dumps(report, indent=2))
    from diagram import diagram

    diagram(out, report)


if __name__ == "__main__":
    main()
