# Fil-C on the ext4 and virtio-net paths

This page covers the single-CPU control experiment. See the [four-CPU serial control](SMP.md) and [parallel stress test](PARALLEL.md) for SMP. From a source checkout, run `make drivers-build` before `make drivers-test`.

[Open the offline comparison](results/drivers/report.html) · [Verification JSON](results/drivers/verification.json) · [NixOS evaluation](results/drivers/desktop.json)

Linux 6.12 boots a freestanding Fil-C runtime at CPL 0 before `start_kernel`, returns to native Linux, and calls the same runtime later from two built-in drivers. The original strict experiment remains a separate image. The driver image intentionally allows native C to run between Fil-C calls. It uses a native static PID 1 and has no general Fil-C libc, desktop or process ABI.

## Repeat the four boots

From this directory on x86-64 Linux, use the included kernel and initramfs with Make, Bash, Python 3.10+, QEMU system x86 with SeaBIOS and e2fsprogs. Put `mke2fs`, `e2fsck` and `debugfs` on PATH. The test needs two local processes able to share a Unix socket pair. Allow 1 GiB of guest RAM plus emulator overhead. No KVM, host mount, tap, port forwarding or root privileges are needed.

```sh
make drivers-test
```

This regenerates the comparison in `results/drivers/`. The runner creates temporary 32 MiB raw files and deletes them after the offline checks. The two guests communicate only with each other over a connected Unix socket pair. QEMU emulates one x86-64 CPU per guest. Use a project path without spaces or commas. The test was exercised with QEMU 10 and e2fsprogs 1.47.2.

| Same workload | With `fil.io` | Control without `fil.io` |
|---|---|---|
| Valid ext4 volume labelled FIL_DENY | Mount gets EACCES, disk SHA-256 unchanged | Mount and unmount succeed |
| Valid ext4 volume labelled FIL_OK | Fil-C returns 4096 on both mounts | Native selection |
| Write, fsync, unmount, mount read-only, read | 33 bytes verified | Same |
| UDP payload starting with DROP to port 39001 | Dropped in virtio-net before GRO | Received by PID 1 |
| UDP containing file bytes | Echo matches file | Same |

Both runs start with byte-identical copies of both disks. The guest program gets the same arguments in each run. After shutdown the runner checks file contents with `debugfs` and each filesystem with `e2fsck -fn`. The negative test requires both an explicit driver denial and a successful delivery in the control. A timeout alone cannot pass. All four guests must reboot cleanly.

## What executes where

1. The Linux entry hook at `x86_64_start_reservations` starts the service once when `fil.io` is selected. [The bootstrap](drivers/service.inc) verifies the supervisor privilege level, private CR3 and interrupt flag, invokes the Fil-C build of the Linux command-line parser, and completes three synchronous collections. The runtime keeps its state after returning to Linux.
2. [The adapter](drivers/adapter.inc) copies a request with at most 1024 data bytes into the handoff page. Maskable interrupts and preemption are disabled. [The assembly bridge](drivers/return.S) saves the native stack and CPU state, switches page tables, calls the low-address runtime, then restores Linux state. The handoff page is read-only in the service mapping. The native runtime copies the request into a Fil-C global through the compiler-generated getter. No live Linux object pointer crosses this interface.
3. [The Linux hooks](drivers/hooks.patch) use [the Fil-C results](drivers/checks.c). On mount, `ext4_load_super` passes the superblock after basic Linux checks. Fil-C rechecks magic and sizes, selects the block size and applies the test label policy. Native Linux compares the result before using it. Linux owns all filesystem operations, the journal and virtio-blk.
4. On receive, `virtnet_receive_done` copies the Ethernet frame before the native protocol translation and generic receive offload (GRO). Fil-C uses Linux's `eth_proto_is_802_3` helper, validates the lab packet format and returns the permitted EtherType or zero. Linux checks agreement and owns the skb, DMA, protocol stack and transmit path.
5. The runner resolves selected entry addresses from `kernel.symbols` and `fil.symbols` and records QEMU TCG block starts in `*.tcg`. [The verifier](drivers/verify.py) checks their order against runtime and serial logs. In the recorded Fil-C run the client entered the service six times and the server four times, including one bootstrap each. Three ext4 calls and five receive calls followed. ARP retries can vary. The control must have zero service entries. These checks cover the selected entry points. Run `python3 test_verifier.py -v` to verify that removing a Fil-C call, changing a block size, delivering the denied datagram or omitting the native mount will fail the audit.

## Build options

Use the [base build dependencies](README.md#running-the-experiment) plus static glibc and e2fsprogs. The compiler and upstream kernel archives are SHA-256 checked. Build scripts use separate output directories and a shared private Linux source tree. Run the base and driver builds in sequence.

```sh
make drivers-build
make drivers-test
```

On Debian 13 amd64, `make setup-drivers` optionally stages missing dependencies and a private Nix CLI under `.work/local`. It uses the signed Debian archive and requires the same system prerequisites as `make setup`. The package list used here is in [debs.lock](results/drivers/debs.lock).

```sh
make setup-drivers
make drivers-nix
```

The tested [local Nix derivation](drivers/local.nix) performs an offline kernel and initramfs build using a private store under `.work/nix`. It imports the downloaded archives and staged tools as inputs. It also uses the Debian host compiler, libc and shell with Nix build sandboxing disabled. No system daemon or host kernel change is required. This is a host-assisted reproduction target. `make drivers-nix` runs the QEMU tests directly from the resulting store path.

## NixOS integration

The separate [nixpkgs derivation](default.nix) supplies Linux, the Fil-C compiler, a patched compiler interpreter and build inputs through nixpkgs. The optional [NixOS module](drivers/nixos.nix) adds the `filinux-lab` command, with the guest and QEMU as dependencies. It leaves `boot.kernelPackages` untouched. Keep the repository together so the module's relative imports resolve.

With a configured x86-64 Linux Nix installation and `<nixpkgs>` available, the following commands target the guest package and standalone runner without activating a host configuration.

```sh
nix-build default.nix
nix-build drivers/eval.nix -o result-lab
./result-lab/bin/filinux-lab
```

To run the parallel pair, also set `programs.filinuxLab.parallel = true;` or build the evaluation fixture with `--arg parallel true`. The [parallel instructions](PARALLEL.md) explain the two Nix paths.

The runner writes raw evidence and verification JSON under `$PWD/filinux-results`. To include the command in an existing NixOS configuration, import the module and set its option.

```nix
{
  imports = [ ./filinux/drivers/nixos.nix ];
  programs.filinuxLab.enable = true;
}
```

The [desktop evaluation fixture](desktop.nix) is only for `make desktop-eval`. It evaluates a GNOME, GDM, ext4 and NetworkManager configuration with the runner enabled and disabled. It asserts the same host kernel derivation and checks runner selection. Do not activate the fixture's placeholder hardware configuration. The recorded evaluation used nixpkgs revision `b6018f87da91d19d0ab4cf979885689b469cdd41` from the NixOS 25.11 channel. The standard guest and runner derivations instantiated successfully. Native nixpkgs compilation, activation and graphical boot remain untested. The executed build used the Debian-hosted local Nix derivation.

## What a desktop port still needs

This kernel is for isolated QEMU research only. It fixes addresses, disables SMP and uses one runtime stack and mutator. The CR3 transition has no safe path for NMIs or machine checks. The driver callbacks perform bounded synchronous work with interrupts masked. The lab accepts only small ARP and simple unfragmented IPv4 UDP frames, with no ordinary TCP, IPv6 or VLAN support. The test policies demonstrate control flow and offer no security guarantees.

A practical next step is to move parsing of larger inputs into a scheduled worker with a bounded queue and explicit buffer ownership. Preserve Linux's interrupt and DMA completion rules. Define how late, invalid and failed results are handled per driver. Measure the interrupt-off time, packet loss and mount latency against the native control. Per-CPU entry stacks, safe exceptions and nested entry, coordination of GC roots across CPUs, and tests for memory pressure, device teardown and suspend must precede an SMP desktop. A strict all-Fil-C kernel would additionally require porting the Linux core and each reachable driver path. Nix packaging alone cannot provide these semantics.

## Build records

The following Nix logs are historical records of the original single-CPU build. The current build manifest records the six inputs tested by the latest direct run.

[Kernel build log](results/drivers/nix-build.log) · [Test run](results/drivers/nix-verify.log) · [Build manifest](results/drivers/build.txt)

The native guest test uses statically linked Debian glibc. See [the Debian notices](results/drivers/glibc-COPYRIGHT) and [LGPL 2.1](results/drivers/LGPL-2.1). Rebuild or relink the included [PID 1 source](drivers/init.c) with `INIT_CC` and [the initramfs script](drivers/initrd.sh) after building the guest kernel.
