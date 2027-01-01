"""Build the offline code walkthrough from source lines and runnable Python examples."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from textwrap import dedent

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/guide/lessons.js"
# Source links should keep pointing to the exact lines even as main moves.
REVISION = "00a2230a52864c55401dc39f9d6a1944afae880a"
lessons = []
sources = {}


def excerpt(path, first, last):
    key = f"{path}#{first}-{last}"
    if key not in sources:
        lines = (ROOT / path).read_text().splitlines()
        assert 1 <= first <= last <= len(lines), key
        sources[key] = dict(path=path, first=first, last=last,
                            lines=lines[first - 1:last])
    return key


def step(label, icon, source, focus, python, note):
    src = sources[source]
    assert src["first"] <= focus[0] <= focus[1] <= src["last"]
    return dict(label=label, icon=icon, source=source, focus=focus, python=python, note=note)


def lesson(slug, name, title, lead, steps, program, experiment, choices, evidence, takeaway, quiz):
    program = dedent(program).strip()
    for item in steps:
        first, last = item["python"]
        assert 1 <= first <= last <= len(program.splitlines()), item
    # Only the examples authored here are run, never input from a visitor or repository excerpts.
    cases = []
    for label, value, expected, why in choices:
        example = program.replace("INPUT", repr(value))
        output = subprocess.check_output([sys.executable, "-I", "-S", "-c", example],
                                         text=True, timeout=5).strip()
        assert output == expected, (slug, label, output, expected)
        raw = value.decode() if isinstance(value, bytes) else value
        cases.append(dict(label=label, value=repr(value), input=raw, output=output, why=why))
    lessons.append(dict(slug=slug, name=name, title=title, lead=lead, steps=steps,
                        program=program, experiment=experiment, cases=cases,
                        evidence=evidence, takeaway=takeaway, quiz=quiz))


patch = excerpt("kernel/linux-6.12.patch", 25, 26)
early = excerpt("kernel/handoff.c", 94, 104)
service = excerpt("drivers/service.inc", 23, 30)
lesson(
    "boot", "Boot sequence", "How Linux enters Fil-C",
    "Linux can run selected C functions with extra memory checks. Follow a four-CPU virtual machine as it starts up in QEMU.",
    [
        step("Linux starts", "machine", patch, (25, 25), (1, 2),
             "The kernel manages memory and devices. The `+` in this patch adds one call to Linux’s startup file, `head64.c`. The parentheses in `fil_early()` mean “run this function now.”"),
        step("Check flags", "terminal", early, (100, 101), (3, 6),
             "QEMU passes startup options to Linux as text. `strstr` looks for a piece of that text. This run contains `fil.io`, so Linux calls `fil_start_service()`. The earlier `fil.strict` branch leads to a separate, one-way test."),
        step("Enter Fil-C", "chip", excerpt("smp/kernel.inc", 39, 52), (47, 49), (7, 7),
             "`FIL_START` asks the runtime to initialize. `fil_borrow` saves Linux’s working state and switches the CPU to the runtime’s memory layout. Inside, the runtime calls functions compiled by Fil-C. Python represents this trip with a print statement."),
        step("Linux resumes", "layers", patch, (26, 26), (8, 8),
             "The service returns successfully, then `fil_early()` returns. Linux reaches its existing `start_kernel()` call and continues booting. Later, the disk and network drivers can ask Fil-C to check data again."),
    ],
    """
    flags = INPUT
    print("Linux enters fil_early")
    if "fil.strict" in flags:
        print("One-way test")
    else:
        if "fil.io" in flags:
            print("Run Fil-C and return")
        print("Continue to start_kernel")
    """,
    "Change the boot options",
    [
        ("fil.io", ["fil.io"], "Linux enters fil_early\nRun Fil-C and return\nContinue to start_kernel",
         "The service runs and returns. This is the path shown above."),
        ("fil.strict", ["fil.strict"], "Linux enters fil_early\nOne-way test",
         "The strict test takes control and ends without a normal Linux boot."),
        ("No flag", [], "Linux enters fil_early\nContinue to start_kernel",
         "The new hook still runs. Neither branch starts Fil-C during early boot."),
    ],
    excerpt("results/parallel/run-1/client.debug", 1, 4),
    "The four-CPU guest returned to Linux. CPL=0 means the runtime ran with kernel privileges. Most of the kernel still uses ordinary C.",
    ["Which line was added to Linux?", ["start_kernel();", "fil_early();"], 1,
     "The plus sign marks the added line. start_kernel() was already there."],
)

parser = excerpt("boot/workload.c", 6, 15)
lesson(
    "parser", "Boot options", "Why parse_boot() returns 1",
    "Follow the text `fil.probe=filc` from the boot command into a 32-byte array, then back to the caller as a number.",
    [
        step("Call the parser", "terminal", service, (25, 25), (12, 12),
             "Inside the service, `invoke` runs the function that Fil-C compiled from `parse_boot()`. The compiler supplies the name `pizlonated_parse_boot`. The outer `require` checks that the result equals 1. Python prints the answer so you can see it."),
        step("Find the value", "memory", parser, (11, 11), (3, 5),
             "This Linux helper was compiled with Fil-C. It searches `bootline` for the last `fil.probe` option, copies the value and returns its length. `sizeof value` gives it 32 bytes of space. The letters f, i, l, c fill positions 0 through 3. A zero byte ends the text at position 4."),
        step("Compare text", "chip", parser, (11, 13), (6, 7),
             "`!=` means “different from” and `||` means “or.” Any wrong length, letter or ending returns 0. Python can compare the whole string in one expression."),
        step("Return a mode", "layers", parser, (14, 14), (8, 10),
             "`condition ? 2 : 1` chooses 2 if the condition is true, otherwise 1. This run has no `fil.bad` flag. The service expects 1, so it continues to the memory test."),
    ],
    """
    def parse_boot(words):
        value = ""
        for word in words:
            if word.startswith("fil.probe="):
                value = word.split("=", 1)[1]
        if value != "filc":
            return 0
        if "fil.bad" in words:
            return 2
        return 1

    print(parse_boot(INPUT))
    """,
    "Try a different command line",
    [
        ("Normal", ["fil.probe=filc", "fil.io"], "1", "The value matches and fil.bad is absent. The service can continue."),
        ("Add fil.bad", ["fil.probe=filc", "fil.bad"], "2", "The bounds-test caller uses mode 2 to trigger a deliberate bad read. The ordinary service requires mode 1."),
        ("Wrong value", ["fil.probe=test"], "0", "Four letters alone are insufficient. The first comparison of the letters fails."),
        ("Two values", ["fil.probe=old", "fil.probe=filc"], "1", "The last matching option wins, just as in the original boot test."),
    ],
    excerpt("results/parallel/run-1/client.serial", 2, 2),
    "The saved command contains fil.probe=filc and fil.io. The Python example models these simple options and omits the rest of the Linux parser.",
    ["What does fil.probe=nope with fil.bad return?", ["0", "1", "2"], 0,
     "The early return on line 13 happens before the fil.bad check."],
)

bad = excerpt("boot/workload.c", 58, 62)
lesson(
    "bounds", "Memory bounds", "One byte past the end",
    "A 32-byte array has positions 0 through 31. See how a deliberately invalid read tests the checks that Fil-C adds during compilation.",
    [
        step("Reserve space", "memory", parser, (7, 7), (1, 2),
             "Each `char` occupies one byte. `value[32]` in this declaration reserves 32 of them. The parser later fills in the letters of `filc`. Python’s bytearray gives us the same number of positions."),
        step("Choose an index", "terminal", bad, (58, 58), (3, 3),
             "`bad_index` holds 32. The word `volatile` makes the compiled function read the stored number when it runs. The test deliberately chooses the first position beyond the array."),
        step("Try to read", "chip", bad, (61, 61), (4, 5),
             "Here brackets select a byte. There is no handwritten `if`. Fil-C inserts an access check when it compiles this function. At index 32 that check fails before the byte is read. Python’s closest equivalent is an IndexError."),
        step("Reject the read", "shield", excerpt("boot/runtime.c", 84, 96), (91, 94), (6, 7),
             "This is the failure handler. It verifies that the test attempted a one-byte read at offset 32 in a 32-byte object. Only that expected failure earns `PASS bounds`. This QEMU test then exits."),
    ],
    """
    value = bytearray(32)
    value[:4] = b"filc"
    index = INPUT
    try:
        print(value[index])
    except IndexError:
        print("Read rejected")
    """,
    "Move the read position",
    [
        ("32", 32, "Read rejected", "The array ends immediately before position 32. This is the saved test case."),
        ("31", 31, "0", "The final byte is valid. Its numeric value is zero in this example."),
        ("0", 0, "102", "The first byte is f. Python prints its numeric character code, 102."),
        ("3", 3, "99", "The fourth byte is c, which has character code 99."),
    ],
    excerpt("results/bounds.debug", 3, 6),
    "This separate, single-CPU test used fil.strict and fil.bad. The compiler-generated check caught the read while the guest was running with kernel privileges.",
    ["What is the largest valid index in a 32-byte array?", ["30", "31", "32"], 1,
     "Counting from 0 gives 32 positions by the time you reach 31."],
)

grow = excerpt("boot/workload.c", 33, 47)
lesson(
    "memory", "Garbage collection", "When can memory be reused?",
    "Make two objects point to each other. Then remove the only outside reference and watch the garbage collector reclaim both.",
    [
        step("Allocate", "memory", grow, (35, 36), (1, 4),
             "`zgc_alloc` reserves space for each object. `a` and `b` are pointers, which tell the program where those objects live. In Python, two dictionaries play the same role as the two C records."),
        step("Connect", "link", grow, (37, 40), (5, 5),
             "`a->next = b` sets the next field of A to point at B. The following line points B back at A. The pair forms a cycle. During the loop the collector can still find the objects through the active function’s local variables."),
        step("Keep a root", "chip", grow, (45, 45), (6, 7),
             "`root` is a global pointer. After grow returns, the local names are gone, but the collector can still follow root to A, and A to B. It keeps both objects. The Python function returns A to create the same outside reference."),
        step("Drop the root", "layers", excerpt("boot/workload.c", 50, 56), (53, 54), (8, 12),
             "Writing 0 clears the pointer. Neither object can now be reached from outside the cycle. The next `collect()` marks their slots as available. Python’s weak references let us observe this without keeping the objects alive."),
    ],
    """
    import gc, weakref
    class Node(dict): pass
    def grow():
        a, b = Node(), Node()
        a["next"], b["next"] = b, a
        return a, [weakref.ref(a), weakref.ref(b)]
    root, refs = grow()
    drop_root = INPUT
    if drop_root:
        root = None
    gc.collect()
    print(sum(ref() is not None for ref in refs), "live")
    """,
    "Keep or remove the last outside pointer",
    [
        ("Drop root", True, "0 live", "The two objects still pointed to each other, but neither was reachable. Both were reclaimed."),
        ("Keep root", False, "2 live", "The outside reference keeps A alive, and A keeps B alive. The Python collector differs from the lab’s fixed-size collector."),
    ],
    excerpt("results/parallel/run-1/client.debug", 2, 2),
    "Three collections run during service startup. The first two keep the pair alive. The third reclaims both. The runtime verifies these counts before printing this message.",
    ["After grow returns, what keeps B alive?", ["Its number 42", "The path from root to A to B"], 1,
     "The collector follows pointers from reachable objects. A number alone cannot keep an object alive."],
)

mount = excerpt("drivers/hooks.patch", 22, 31)
size = excerpt("drivers/checks.c", 29, 41)
lesson(
    "disk", "Disk mounts", "How a disk gets turned away",
    "Mounting makes a disk’s files available at a directory. The lab gives Linux two valid ext4 disks and adds a test rule for one of them.",
    [
        step("Request mount", "disk", excerpt("drivers/init.c", 68, 79), (72, 72), (1, 2),
             "Inside the virtual machine, a program asks Linux to make the second disk, `/dev/vdb`, available at `/mnt`. Its filesystem is ext4. The example uses its label and block-size field as inputs."),
        step("Ask Fil-C", "chip", mount, (23, 23), (3, 3),
             "The patch to Linux sends a copy of the 1,024-byte filesystem header, called a superblock, for checking. `FIL_SUPER` identifies this request. Fil-C returns a block size or zero."),
        step("Read the label", "tag", size, (35, 40), (4, 6),
             "`s + 120` locates the disk label in the header. If its first eight letters spell `FIL_DENY`, the code returns 0. Otherwise, a left shift of 1024 by two gives 4096. The example assumes a valid header and focuses on the label rule."),
        step("Decide", "shield", mount, (25, 28), (7, 8),
             "`!blocksize` means the answer was zero. In that case, or if Linux disagrees with the size, it returns `EACCES` (permission denied). Otherwise, Linux continues its own mount checks."),
    ],
    """
    label = INPUT
    log_block = 2
    def block_size(label):
        if label.startswith("FIL_DENY"):
            return 0
        return 1024 << log_block
    size = block_size(label)
    print("Denied" if not size else f"{size} bytes")
    """,
    "Switch the disk label",
    [
        ("FIL_DENY", "FIL_DENY", "Denied", "The test rule returns zero. Linux refuses this mount even though the disk is valid."),
        ("FIL_OK", "FIL_OK", "4096 bytes", "The header passes the label test. The next step is Linux’s own validation."),
    ],
    excerpt("results/drivers/client.serial", 170, 173),
    "With fil.io enabled, vdb was denied and vda mounted. The control boot mounted a byte-identical copy of vdb. The label rule was written for this test. Fil-C adds memory checks to the code that implements it.",
    ["Who decides that FIL_DENY is special?", ["The test rule in checks.c", "Every ext4 filesystem"], 0,
     "The rule is explicit on lines 37–39. Fil-C does not automatically assign meanings to disk labels."],
)

frame = excerpt("drivers/hooks.patch", 49, 64)
packet = excerpt("drivers/checks.c", 56, 66)
lesson(
    "network", "Network packets", "Which packets get through?",
    "A client sends two messages over a virtual network. Follow one message into the receiving Linux driver before an application sees it.",
    [
        step("Send data", "envelope", excerpt("drivers/init.c", 129, 136), (130, 132), (1, 2),
             "The client sends `DROP this datagram` and then the text read from the test disk. Each is a UDP datagram, a single network message. The receiving application listens on port 39001."),
        step("Copy the frame", "memory", frame, (54, 57), (3, 3),
             "The virtio-net driver checks the length and copies the incoming bytes into an array. A frame is a packet with its Ethernet header. Fil-C gets a snapshot, so it can check bytes without following Linux’s internal pointers."),
        step("Check the prefix", "chip", packet, (61, 64), (4, 5),
             "After validating headers and lengths, this rule reads the destination port and the first four message bytes. The special case needs port 39001 and a payload starting with `DROP`. Python starts with an already validated UDP message."),
        step("Deliver or drop", "shield", frame, (58, 63), (6, 6),
             "A zero answer tells Linux to discard the frame. For an accepted frame, Linux checks the returned protocol against the Ethernet header and continues processing. A later message reaches the server and is echoed."),
    ],
    """
    port = 39001
    message = INPUT
    snapshot = bytes(message)
    blocked = (port == 39001 and
               snapshot.startswith(b"DROP"))
    print("Drop" if blocked else "Continue")
    """,
    "Choose a message",
    [
        ("DROP…", b"DROP this datagram", "Drop", "The first four bytes exactly match the lab rule on this port."),
        ("File contents", b"Fil-C ext4 to virtio-net via UDP\n", "Continue", "The normal file text passes this check and can reach the application."),
        ("drop…", b"drop this datagram", "Continue", "This extra Python case uses lowercase letters. The comparison is case-sensitive."),
    ],
    excerpt("results/drivers/server.serial", 161, 163),
    "The single-CPU server discarded a 60-byte frame and still echoed the file. In the control boot with fil.io omitted, the application received the DROP message too.",
    ["Would DROP on port 39002 trigger this specific rule?", ["Yes", "No"], 1,
     "Both the prefix and destination port must match. Other header checks still apply."],
)

work = excerpt("smp/work.c", 19, 34)
phase = excerpt("smp/kernel.inc", 189, 204)
lesson(
    "parallel", "Four virtual CPUs", "Two workers, one collector",
    "Linux assigns workers to virtual CPUs 0 and 1, a coordinator to CPU 2, and a disk workload to CPU 3. See which parts can overlap.",
    [
        step("Issue work", "terminal", phase, (192, 199), (1, 4),
             "The coordinator gives each worker permission to start. When parallel mode is on, it can send both requests before waiting. In serial mode it waits for each worker immediately. Python lists the order of these events."),
        step("Allocate pairs", "chip", work, (21, 29), (4, 4),
             "Each worker makes a pair of linked objects in its own part of the shared heap. Each has 64 slots. A compiler-inserted check in the loop pauses the worker where the collector can find its live pointers."),
        step("Wait for both", "link", phase, (201, 203), (7, 8),
             "`fil_join` waits for a worker’s reply. Only after both have paused can the coordinator inspect all four objects. The example models the ordering with a list. It does not measure real CPU overlap."),
        step("Collect", "layers", excerpt("smp/kernel.inc", 251, 259), (256, 259), (9, 10),
             "First the collector finds the paused workers’ objects. Each worker then shares its pair and the collector checks again. Each reads and clears the other’s reference. The final sweep reclaims four objects. Collection stays ordered."),
    ],
    """
    parallel = INPUT
    events = []
    for worker in (0, 1):
        events.append(f"start {worker}")
        if not parallel:
            events.append(f"wait {worker}")
    if parallel:
        events.extend(["wait 0", "wait 1"])
    events.append("collect")
    print(" → ".join(events))
    """,
    "Compare the order of operations",
    [
        ("Parallel", True, "start 0 → start 1 → wait 0 → wait 1 → collect", "Both workers get a request before the first wait. This allows overlap without guaranteeing it."),
        ("Serial", False, "start 0 → wait 0 → start 1 → wait 1 → collect", "The second request comes after the first reply. The two allocations cannot overlap."),
    ],
    excerpt("results/parallel/verification.json", 62, 73),
    "In the first client measurement, 119 of 1,152 rounds had overlapping allocations. The serial comparison had zero. The measurements demonstrate overlap and do not establish a speedup.",
    ["Can the collector sweep while either worker is allocating?", ["Yes", "No"], 1,
     "The coordinator waits for both workers before scanning. Only the initial private allocations may overlap."],
)

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true", help="Check all examples and the saved snapshot")
    args = cli.parse_args()
    data = dict(revision=REVISION, sources=sources, lessons=lessons)
    js = "// Generated by python3 tools/guide.py\nconst guide = " + json.dumps(
        data, ensure_ascii=False, indent=2) + ";\n"
    if args.check:
        if not OUT.exists() or OUT.read_text() != js:
            sys.exit("Guide out of date. Run python3 tools/guide.py")
    else:
        OUT.write_text(js)
    print(f"{len(lessons)} chapters, {sum(len(x['cases']) for x in lessons)} Python examples, {len(sources)} source excerpts")
