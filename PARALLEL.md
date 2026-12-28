# Parallel allocation on a four-CPU Fil-C guest

[Three-run report](results/parallel/verification.json) · [Client log](results/parallel/run-1/client.serial) · [Server log](results/parallel/run-1/server.serial) · [Disk checks](results/parallel/run-1/fsck.log) · [Serial control](SMP.md) · [Nix run](results/parallel/nix-run.json)

Two Linux kernel threads can allocate concurrently in Fil-C, park at a compiler poll, and survive a collection on a third CPU. Linux continues to service ext4 and virtio-net requests during these rounds. The proof uses a fixed workload on Linux 6.12 and QEMU 10.0.13 with multi-threaded TCG.

## Results

Each row measures the interval between the guest's `SMP begin` and `SMP end` records. A round comprises three collections. The server starts measuring before the client boots, so its counts include that wait.

| Run | Client rounds | Client rounds with overlapping allocations | Server rounds | Server rounds with overlapping allocations | Client intervals with both I/O paths |
|---|---:|---:|---:|---:|---:|
| [1](results/parallel/run-1) | 1,152 | 119 | 1,799 | 273 | 54 |
| [2](results/parallel/run-2) | 1,140 | 132 | 1,788 | 335 | 59 |
| [3](results/parallel/run-3) | 1,426 | 93 | 2,151 | 103 | 55 |
| [Short serial control](results/smp/verification.json) | 157 | 0 | 711 | 0 | 6 |

The parallel runs used fresh disks, socket pairs and guests. Each passed 64 concurrent disk batches, 1,025 UDP round trips and an independent offline read of generation 064. The client saw one denied mount and the server rejected the designated UDP datagram. Both guests rejected offlining CPU1 with `EBUSY` and verified that it remained online. These observations establish progress and correctness for the test. The shorter serial workload does not establish a performance baseline.

## Run or replay

Use x86-64 Linux, Python 3.10+ and a native C compiler for the offline audit. The [collector fixture](tests/gc_host.c) uses synthetic compiler frames mapped at guest addresses with `MAP_FIXED_NOREPLACE`. Two cases share a root through different frame chains. Ten other cases must stop at specific collector checks. The integration boots exercise the actual Fil-C compiler frames.

```sh
make smp-parallel-audit
make smp-audit
python3 test_verifier.py -v
```

For a build, install the [base prerequisites](README.md#running-the-experiment), static glibc and e2fsprogs. QEMU must support `-d exec,nochain,tid`. Allow memory for two 512 MiB guests and emulator overhead. Use a project path without spaces or commas. Debian 13 amd64 users can stage the optional local tools with `make setup-drivers`. Run build profiles sequentially because they patch one private Linux source tree.

```sh
make smp-parallel       # build, run three pairs, replay and run negative checks
make smp-parallel-test  # repeat three times using the existing SMP images
make smp-test           # same images, serial grants, eight batches and 128 echoes
```

To inspect one isolated run without replacing the three-run report, use this command from the project root.

```sh
bash -ec 'source tools/env.sh; python3 smp/run_smp.py --parallel --out .work/one-pair'
```

[The launcher](drivers/run.py) checks six build inputs and the symbol set before starting a guest. It stages logs alongside the output directory, checks input hashes again and publishes `verification.json` last. On failure it prints the staging path. Keep the corresponding [build manifest](results/parallel/build.txt) with the evidence. Rebuilding can change symbol addresses. The published traces replay without the large kernel binaries or raw TCG files.

## Runtime boundaries

The early x86 hook initializes the freestanding runtime before `start_kernel`. After Linux brings up four CPUs, the [kernel adapter](smp/kernel.inc) disables hotplug in the opted-in guest, binds workers to CPUs 0 and 1, and binds their coordinator to CPU 2. The service becomes available to drivers only after the first successful round. `fil.io` selects the service. Adding `fil.parallel` enables overlapping allocation grants.

1. The coordinator issues an allocation command to each owner before waiting for either reply. Both sides check 64-bit grant and completion epochs. Each [Fil-C worker](smp/work.c) allocates a two-node cycle in its own 64-slot bank. An atomic bit records the interval from the first allocation to the compiler poll. If the second worker enters during that interval, the round counts once toward `concurrent`. No worker spins waiting for the other.
2. Both workers [park](smp/park.S) on private stacks. Linux waits for both completions with interrupts enabled. The [collector](boot/gc.c) checks the active bitmap, saved stack pointers, frame bounds, parent ordering and auxiliary root ranges. It traverses both chains and requires four live objects. Shared roots are visited by both owners and marked once.
3. An IPI targets alternating CPUs while the stacks remain parked. A real hard-IRQ callback attempts a nested service entry, verifies that the occupied CPU rejects it, then calls the allocation-free Fil-C heartbeat. Idle-loop deliveries have their own count. On each successful bridge return the kernel checks CPU identity, CR3 and interrupt state. The IPI and device paths use dedicated stacks and compiler state. NMI requests are refused.
4. Workers resume in order and publish their cycles. A second collection keeps all four objects through global roots. Each worker checks and clears its peer's graph. The third collection must reclaim exactly four objects. Later rounds must reuse both slots in each bank. Publication, consumption and collection remain serialized.

The kernel publishes completed rounds under a sequence lock. At each snapshot, `reclaimed = 4 × rounds`, `blocked = ipi` and `ipi + idle = rounds`. Device counters advance independently. `overlap` counts collection intervals in which both mount and receive counters advanced. It measures I/O progress within an interval. The distinct `concurrent` counter measures overlapping allocation lifetimes. Neither metric resolves simultaneous instruction execution.

## I/O and trace checks

The [native guest init](smp/init.inc) creates generation 000, then coordinates a disk child on CPU 3 with a UDP process on CPU 2. Each batch writes the next generation, fsyncs, unmounts and reads it back through a read-only mount while the parent exchanges 16 numbered echoes of the previous readback. A final echo carries generation 064. NAPI receive runs on CPU 0. The host checks both filesystems with `e2fsck -fn` before and after the boots, verifies that the denied disk's SHA-256 stayed unchanged and reads `/proof.txt` with `debugfs`.

QEMU writes one trace per host thread in the parallel run. [The audit](smp/audit.py) identifies the guest CPU, rejects mixed streams and matches cancelled translation attempts to their immediately preceding block in the same stream. The [compact trace](results/parallel/run-1/client.trace.json) has a symbol dictionary and four strings indexed by vCPU. Each character represents one accepted function-entry PC. The diskless server can have an empty CPU 3 stream.

The audit checks per-CPU order, including each owner’s bridge, park, alternating IPI, resume and consumption, and reconciles the hard-IRQ count at the published round. It checks three scans per completed round and allows a final partial round during shutdown. The streams have no shared timestamp. Cross-CPU synchronization is checked by the kernel's epoch and completion protocol. The serial control retains its ordered combined trace.

## Nix and NixOS

`make smp-parallel-nix` uses the private, Debian host-assisted Nix build after `make setup-drivers`. It runs a fresh parallel pair from the store and saves a [separate report](results/parallel/nix-run.json). `make smp-nix` runs the [serial control](results/smp/nix-run.json) from that build. The local derivation runs with Nix sandboxing disabled and depends on host GCC, libc and shell.

The clean local store output `dj5crjx981sfisi0p2ppqci13384d1aq-filinux-smp-6.12` matched all six [direct-build hashes](results/parallel/build.txt). Its parallel pair recorded 154 client and 424 server rounds with overlapping allocations. Both serial counts were zero.

For the standard nixpkgs route, use an x86-64 Linux installation with `<nixpkgs>` configured.

```sh
nix-build default.nix --arg smp true
python3 smp/run_smp.py --parallel --images result --out filinux-results
nix-build drivers/eval.nix --arg parallel true -o result-lab
./result-lab/bin/filinux-lab
```

Alternatively import the module from a NixOS configuration, adjusting the repository path as needed.

```nix
{
  imports = [ ./fil-c-linux/drivers/nixos.nix ];
  programs.filinuxLab.enable = true;
  programs.filinuxLab.parallel = true;
}
```

The installed command runs a single guest pair. The [NixOS 25.11 GNOME fixture](results/parallel/desktop.json) used nixpkgs revision `b6018f87da91d19d0ab4cf979885689b469cdd41` and evaluated with ext4 and NetworkManager. Both settings of the runner retained the same host kernel derivation. The standard packages were instantiated. The actual QEMU boots used direct builds and Debian-hosted Nix. No NixOS desktop was activated or booted.

## Limits

This is an isolated, fixed-address, non-preemptible emulator experiment. Linux and the bridge are trusted. The runtime can reach kernel mappings. The two-worker allocator supports the tested allocation class and bounded graph shapes. Collection is cooperative and non-moving. NMI execution, machine checks, CPU removal, interrupt latency guarantees, arbitrary modules and general-purpose Fil-C userspace remain open. Linux still owns ext4, virtio and the network stack. Fil-C validates selected data and returns scalar decisions for the restricted [driver workload](DRIVERS.md).
