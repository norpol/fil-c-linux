# Four-CPU Fil-C serial control

This profile uses the [parallel experiment](PARALLEL.md)'s kernel and initramfs. Omitting `fil.parallel` makes every worker grant serial and selects the shorter workload.

[Verification JSON](results/smp/verification.json) · [Nix test run](results/smp/nix-run.json) · [Build hashes](results/smp/build.txt) · [Client CPU trace](results/smp/client.tsv) · [Server CPU trace](results/smp/server.tsv) · [Client serial log](results/smp/client.serial) · [Server serial log](results/smp/server.serial) · [Filesystem checks](results/smp/fsck.log)

## Reproduce

On x86-64 Linux, use the [base build prerequisites](README.md#running-the-experiment) with static glibc and e2fsprogs. Put `mke2fs`, `e2fsck` and `debugfs` on PATH. The optional Debian 13 staging helper is `make setup-drivers`. Choose a workspace path without spaces or commas. The tests use QEMU 10, two 512 MiB guests and a private Unix socket pair. No network bridge, KVM or host mount is required.

```sh
make smp             # fetch checked archives, build, boot and verify
make smp-test        # repeat from built images
make smp-audit       # offline replay and negative tests using checked-in traces
```

The [build script](smp/build.sh) derives a separate x86-64 configuration from the earlier minimal and driver profiles. It enables ACPI, SMP and four logical CPUs. It preserves fixed addresses, four-level paging, built-in virtio and the unprivileged QEMU launch. Run the three build profiles sequentially because they patch the same private Linux tree.

The [local Nix replay](drivers/local.nix) can be run with `make smp-nix` after staging dependencies. It builds offline from the verified archives with Debian host tools and a private Nix store. As in the original lab, Nix build sandboxing is disabled for this host-assisted derivation. The [standard package](default.nix) also accepts an SMP argument.

```sh
nix-build default.nix --arg smp true
python3 smp/run_smp.py --images result --out results/smp
```

The second command requires Python, QEMU and e2fsprogs on PATH. The NixOS package was evaluated against 25.11. The tested Nix build used Debian-hosted Nix. The optional NixOS command in [DRIVERS.md](DRIVERS.md) defaults to the original single-CPU comparison. Set `programs.filinuxLab.parallel = true;` to run the parallel guest pair.

## Where the work runs

| CPU | Pinned work | Other entry paths |
|---|---|---|
| 0 | First allocating kernel thread | Virtio-net receive in softirq and alternating hard-IRQ probe |
| 1 | Second allocating kernel thread | Alternating hard-IRQ probe |
| 2 | GC coordinator and client UDP process | Initial ext4 setup and control disk |
| 3 | Client disk child | Eight write, sync, unmount and read-only remount batches |

A single CPU can run more than one of these tasks at different times. Both virtual machines expose four CPUs. The server has no test disks. QEMU uses multithreaded TCG, and `irqaffinity=0` directs device interrupts to CPU 0.

### Runtime entry

The boot CPU initializes Fil-C before Linux enters `start_kernel`. Once Linux has brought up the other CPUs and established kernel mappings, a late initcall mirrors the kernel's upper page-table half into the service root. The [SMP bridge](smp/call.S) leaves the native GDT, IDT, GS, TSS and interrupt stacks installed. Each CPU gets a separate guarded service stack, compiler thread record and mailbox. The mailbox is read-only at the low service address. Three further stacks preserve two suspended mutators and the collector. Linux stacks are restored before waiting for a completion.

[The kernel adapter](smp/kernel.inc) masks local IRQs over each bounded call and restores the original flags. A per-CPU guard rejects nested entry. The IPI test calls the entry function again with its lane occupied. It verifies rejection, executes a compiled Fil-C function and checks the returned value, CPU, CR3 and interrupt state. Calls flushed from the idle loop are counted separately. NMI callers are refused. No allocation, collection, sleeps or waits occur on the I/O or hard-IRQ path. The driver receives copied bytes and returns a scalar decision. The request global is resolved before the secondary CPUs can use it.

### Collection protocol

Each allocating thread has private compiler state and a 64-slot bank in the shared heap. In this control, Linux completions grant one thread at a time permission to mutate the heap. Both workers check their grant epochs. Any measured overlap fails this profile. The collector runs three passes per completed round.

1. Both [Fil-C workers](smp/work.c) allocate a two-node cycle. Each pauses inside the compiler's slow poll with its graph rooted in its own frame chain. [The assembly pause](smp/park.S) saves callee-saved registers and returns to Linux. The collector scans both dormant frame chains and requires a nonempty root set from each, allowing a shared object to be marked just once. All four objects must survive.
2. An IPI targets an owner CPU while both workers are parked. Each worker resumes on its own stack and publishes its cycle. The collector checks that the four objects survive through global and heap edges after the original frames have unwound.
3. Each worker reads the other worker's cycle, checks its tags and links, then clears the reference. The last pass requires zero live objects and exactly four additional reclaimed slots. The runtime checks reuse in later rounds. A worker timeout or failed invariant stops the guest.

### What the test proves

The client starts with two valid ext4 volumes. It verifies the denial policy, reads back a file, and starts a disk process on CPU 3. Each of eight pipe-synchronized batches starts a fresh disk cycle and a burst of 16 numbered UDP echoes containing the file bytes. The server must never receive the designated DROP datagram. The host checks both filesystems before and after the boots, verifies the unchanged hash of the denied image and reads the written file independently.

The [verifier](smp/audit.py) correlates the kernel's `/proc/fil_smp` counters, QEMU function-entry PCs and the two PID 1 logs. It removes interrupted translation attempts, checks each completed collection sequence, and requires packet reception on CPU 0 and a collection on CPU 2 between the first and last stress mount decisions on CPU 3. The overlap count records sampling intervals with progress on both I/O paths. It is not a simultaneous-instruction count. The server's measurement includes the time it waits for the client to boot. The coordinator publishes GC and IPI totals for complete rounds under a sequence lock. Device counters are live. The TSV files preserve the order of the selected entries and omit host translation addresses.

## Scope and limitations

Run this profile only in an isolated emulator. This is a fixed four-vCPU, non-preemptible research kernel. Linux and the assembly bridge remain trusted. The mirrored upper half gives the runtime access to kernel mappings. The maskable hard-IRQ and softirq paths were exercised. The kernel disables CPU hotplug for the active lab service. NMI re-entry, machine checks, real-time latency guarantees, arbitrary loadable modules and production hardware are outside the tested scope. The heap has two cooperative mutators with serialized heap access. It does not support arbitrary parallel allocations, moving collection or arbitrary native stack roots. The original restricted ARP and small IPv4 UDP policy still applies. No desktop or general Fil-C userland is installed.
