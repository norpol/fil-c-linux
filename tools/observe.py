"""Observe a guest via QEMU's local GDB stub. No host ptrace, gdb or KVM."""

import json
import os
import re
import select
import struct
import subprocess as sp
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
work = root / ".work"
out = root / "results"


def symbols(path):
    lines = sp.check_output(["nm", "-n", str(path)], text=True).splitlines()
    return {f[2]: int(f[0], 16) for line in lines if len(f := line.split()) == 3}


def probes(mode):
    linux = symbols(work / "build/vmlinux")
    bz = (out / "bzImage").read_bytes()
    compressed = symbols(work / "build/arch/x86/boot/compressed/vmlinux")
    # Linux boot header code32_start, pref_address, init_size. KASLR is off.
    load = struct.unpack_from("<I", bz, 0x214)[0]
    phys, size = struct.unpack_from("<QI", bz, 0x258)
    reloc = phys + size - compressed["_end"]
    points = {
        "compressed.startup_32": load,
        "compressed.startup_64": load + compressed["startup_64"],
        "extract_kernel": reloc + compressed["extract_kernel"],
        "startup_64": phys,
        "__startup_64": phys + linux["__startup_64"] - linux["startup_64"],
    }
    names = (
        "common_startup_64 x86_64_start_kernel copy_bootdata x86_64_start_reservations fil_early"
    )
    if mode in ("reference", "kthread"):
        names += " start_kernel setup_arch mm_core_init early_trace_init sched_init trace_init init_IRQ console_init rest_init kernel_init kthreadd kernel_init_freeable workqueue_init fil_late"
    if mode == "reference":
        names += (
            " driver_init free_initmem run_init_process kernel_execve load_module do_init_module"
        )
    else:
        if mode == "kthread":
            names += " fil_worker"
        names += " fil_switch"
    points.update((k, linux[k]) for k in names.split())
    if mode != "reference":
        low = symbols(out / "fil-boot.elf")
        points["fil_entry"] = low["fil_entry"]
    return {pc: name for name, pc in points.items()}


class Remote:
    def __init__(self, proc):
        self.input = proc.stdout
        self.output = proc.stdin

    def send(self, b):
        self.output.write(b)
        self.output.flush()

    def byte(self):
        if not select.select([self.input], [], [], 15)[0]:
            raise TimeoutError("debugger")
        c = self.input.read(1)
        if not c:
            raise EOFError
        return c

    def read(self):
        assert self.byte() == b"$"
        b = bytearray()
        while (c := self.byte()) != b"#":
            b += c
        assert int(self.byte() + self.byte(), 16) == sum(b) % 256
        self.send(b"+")
        return b.decode()

    def cmd(self, command):
        b = command.encode()
        self.send(b"$" + b + b"#" + ("%02x" % (sum(b) % 256)).encode())
        assert self.byte() == b"+"
        return self.read()

    def monitor(self, command):
        reply = self.cmd("qRcmd," + command.encode().hex())
        output = ""
        while reply.startswith("O") and reply != "OK":
            output += bytes.fromhex(reply[1:]).decode()
            reply = self.read()
        if reply != "OK":
            raise RuntimeError(command + " " + reply)
        return output


def observe(mode):
    trace = work / (mode + ".tcg")
    trace.unlink(missing_ok=True)
    watch = probes(mode)
    steps = []
    cmd = [
        "bash",
        str(root / "tools/qemu.sh"),
        mode,
        "-S",
        "-chardev",
        "stdio,id=debug,signal=off",
        "-gdb",
        "chardev:debug",
        "-D",
        str(trace),
    ]
    with (work / (mode + ".stderr")).open("wb") as log:
        proc = sp.Popen(
            cmd,
            stdin=sp.PIPE,
            stdout=sp.PIPE,
            stderr=log,
            bufsize=0,
            env=dict(os.environ, FIL_SERIAL="file:" + str(out / (mode + ".serial"))),
        )
        try:
            q = Remote(proc)
            assert q.cmd("?").startswith(("T", "S"))
            for pc in watch:
                assert q.cmd(f"Z1,{pc:x},1") == "OK"
            while watch:
                try:
                    signal = q.cmd("c")
                except EOFError:
                    break
                if signal.startswith(("W", "X")):
                    break
                assert signal.startswith(("T05", "S05")), signal
                regs = q.monitor("info registers")

                def reg(name):
                    return int(re.search(r"\b" + name + r"\s*=\s*([0-9a-fA-F]+)", regs)[1], 16)

                pc = reg("[ER]IP")
                if pc not in watch:
                    raise ValueError(regs)
                name = watch.pop(pc)
                steps.append(dict(symbol=name, pc=hex(pc), cs=hex(reg("CS")), cr3=hex(reg("CR3"))))
                assert q.cmd(f"z1,{pc:x},1") == "OK"
                if name == "fil_entry":
                    (out / (mode + ".registers")).write_text(regs)
                    (out / (mode + ".paging")).write_text(
                        q.monitor("info mem") + q.monitor("info tlb")
                    )
                    response = q.monitor("log exec,nochain")
                    if response.strip():
                        raise RuntimeError(response)
            if not watch:
                assert q.cmd("D") == "OK"
            proc.stdin.close()
            rc = proc.wait(timeout=20)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            (out / (mode + ".steps.json")).write_text(json.dumps(steps, indent=2) + "\n")
    print(mode, "status", rc, "stops", len(steps), "missing", list(watch.values()))
    assert not watch, watch
    assert rc == dict(reference=0, strict=33, bounds=35, kthread=37)[mode]


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    for mode in sys.argv[1:] or ["reference", "strict", "bounds", "kthread"]:
        observe(mode)
