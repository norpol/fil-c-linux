# Fil-C Linux kernel lab

[Project website](https://norpol.github.io/fil-c-linux/) · [Parallel experiment](PARALLEL.md) · [Three verified runs](results/parallel/verification.json) · [Serial control](SMP.md) · [Kernel entry and GC](smp/kernel.inc) · [Fil-C workload](smp/work.c)

Linux 6.12 starts a freestanding Fil-C runtime at CPL 0 before `start_kernel`. Two pinned kernel threads allocate into separate parts of a shared heap. A third thread collects their live objects at compiler safepoints. Selected ext4 and virtio-net decisions enter Fil-C on separate, allocation-free paths. Linux owns scheduling, drivers and userspace.

Each of three consecutive QEMU runs passed 64 concurrent ext4 batches and 1,025 UDP round trips between two four-vCPU guests. In the client measurement windows, allocations overlapped in 119, 132 and 93 rounds. The serial control reported zero such rounds.

```sh
make smp-parallel-audit  # replay the published evidence and check the C collector
make smp-parallel        # build the guest, run three pairs, then audit
make smp                 # same images, serial allocation control
```

See [PARALLEL.md](PARALLEL.md) for the trace format, NixOS runner, build instructions and limits. Git contains source, recipes and normalized evidence. Generated kernels, initramfs files, full TCG logs and build caches stay out of version control. The original experiments below use separate build profiles.

## Project website

**New to the code?** Start the [interactive walkthrough](https://norpol.github.io/fil-c-linux/guide.html). Select a diagram step to compare the highlighted C with a small Python example. Try a different input, download the example or expand the saved QEMU log. To use the guide offline, open `docs/guide.html` in a browser. Source links open the corresponding lines on GitHub.

Run `python3 tools/guide.py --check` to test the Python examples and compare the guide with the source files. After changing a lesson or excerpt, update the line ranges and source revision in [tools/guide.py](tools/guide.py) as needed, then run `python3 tools/guide.py` to regenerate the static data.

The [live site](https://norpol.github.io/fil-c-linux/) uses the files in [docs](docs) on `main`. GitHub Pages serves a copy from the root of `gh-pages`. To publish a new snapshot after committing site changes to `main`, run the following from the repository root. The push is a fast-forward and leaves the working tree unchanged.

```sh
git fetch origin main gh-pages
source=$(git rev-parse origin/main)
site=$(git commit-tree "$source:docs" -p origin/gh-pages -m "Publish docs from $source")
git push origin "$site:refs/heads/gh-pages"
```

## Single-CPU experiments

**For ext4, networking and NixOS**, see the [driver experiment](DRIVERS.md) and [interactive comparison](results/drivers/report.html). Run `make drivers` to build and replay the four driver boots. The second kernel supports returning from Fil-C to native Linux and re-entering on selected I/O paths. The original strict test below retains its one-way handoff.

## Original boot experiments

This is a QEMU-only research kernel. One Linux 6.12 bzImage supports a native reference boot, a strict pre-scheduler Fil-C test, a bounds failure test and a kernel-thread experiment. Open [the standalone trace report](results/report.html) or [the boot diagram](results/boot.svg). The report works offline and has searchable tables.

**Boundary of the result.** The strict boot enters an embedded freestanding Fil-C environment in supervisor mode after x86 setup and before Linux's generic start_kernel. It runs the actual Linux x86 command-line parser compiled by Fil-C. It then deliberately attempts to execute the unported start_kernel and verifies the resulting instruction-fetch fault. The native reference alone runs userspace. Porting the remaining Linux kernel and a full Fil-C userland is still open. No hardware run or claim of historical priority is implied.

## Running the experiment

Use Linux x86-64 with Bash, Make and QEMU system x86 (tested with Debian 13 and QEMU 10). Run `make build` first when starting from a source checkout. No disk image, network, KVM, host root or guest shell is required.

```sh
make reference
make strict
make bounds
make kthread
```

All boots use one emulated CPU and 512 MiB. The native serial output goes to stdout. Port 0xe9 diagnostics appear at the end of each make target. If using the launcher directly, QEMU's debug-exit device returns 33 for the expected NX fault, 35 for the rejected access, 37 for the kernel-thread proof and 63 for a runtime panic. A reference reboot exits with 0. Use the make targets to translate these codes into pass/fail.

For a fresh build install GCC, binutils, Make, Perl, Python 3.10+, curl, xz, gzip, patch, Linux UAPI headers, libc development files, OpenSSL, zlib, libelf development files, flex, bison, m4, bc, QEMU system x86 with SeaBIOS and Graphviz. Use a path without spaces.

```sh
make test
```

The optional `make setup` before `make test` stages missing QEMU, SeaBIOS, libelf and parser tools under .work/local on Debian 13 amd64. This helper needs dpkg tools, sqv and Debian archive keys. It checks the signed release, package index and package SHA-256 values. It never installs system packages. The live Debian mirror can change. The versions used here are recorded in results/debs.lock. On other distributions use system packages.

The build checks both upstream tarballs, patches a private source tree under .work, configures an x86-64 tinyconfig derivative, compiles the Fil-C payload separately and embeds its flat binary in the kernel. Set JOBS to adjust the parallel build. Use `make build` for compilation only. `make report` repeats offline analysis on an existing build and its raw .work traces. Build and test tools never install a kernel on the host.

## How to read the evidence

1. **Native reference.** Host-side GDB remote breakpoints over a private stdio pipe trace the two compressed entry points, the relocated decompressor and early architecture code. The loader addresses come from the bzImage header and ELF symbols. GDB stops represent first hits at selected addresses. Linux tracepoints then record tasks, initcall levels, starts, returns, exec and module loading. A fixed trace clock prevents a late clock change from clearing the ring buffer. The tiny initramfs runs a static syscall-only PID 1 that loads test_module.ko and dumps tracefs. The module load event precedes the callback. Its successful result is checked separately.
2. **Strict.** The inserted hook in x86_64_start_reservations runs after boot data has been copied. A page-aligned assembly bridge flushes global translations and changes CR3. Only this bridge remains executable at high kernel addresses. The first unported page is present, read-only and NX. A supervisor-only 2 MiB window at 0x40000000 contains the code, read-only data, runtime heap, stack with a guard page, and a read-only handoff record. This keeps auxiliary addresses inside the compiler's 48-bit encoding. No arbitrary Linux pointers are imported. The checked command-line array is populated via its Fil-C global getter.
3. **Bounds.** A separate guest reads byte 32 of a 32-byte array. Success requires entry into Fil-C's compiler-generated failure path and verification of the failed operation's size and offset. A CPU page fault here is a failure.
4. **Kernel thread.** In rest_init Linux creates PID 1 before kthreadd. PID 1 initially runs kernel code. After kthreadd is ready, an early initcall starts fil-gc. The worker verifies PF_KTHREAD, sleeps and resumes, disables interrupts, then performs the same one-way switch. This demonstrates a scheduled launch of the synchronous collector. It does not provide a concurrent service or return to Linux scheduling.

[CPU stops](results/reference.steps.json), [initcalls](results/initcalls.tsv), [raw trace](results/ftrace.txt), [page tables](results/strict.paging), [actual strict boot](results/strict.debug) and [verification results](results/verification.json) are included. Trace timestamps include debugger pauses and emulation overhead. Order is evidence of execution, not a complete dependency graph. ENODEV from unsupported hardware paths and EINVAL from microcode initialization are recorded rather than suppressed.

## Runtime design and trust boundary

The compiler is the verified [Fil-C 0.682 release archive](https://github.com/pizlonator/fil-c/releases/tag/v0.682). Its own version string reports 0.681. See [the build manifest](results/build.txt). The freestanding build omits its hosted libc. We preserve the lowering, restore noredzone to generated functions including thunks, and use the same LLVM 20 backend with passes disabled to avoid a second lowering. The payload disassembly is checked for direct red-zone references, SIMD and system-call instructions.

The native trusted components are the assembly entry and exception paths, ABI adapter, allocator and collector. The parser and workload are Fil-C translation units. The parser is built directly from Linux arch/x86/lib/cmdline.c with an include shim matching CONFIG_CMDLINE_BOOL=n. The compiler emits capability checks, function objects, a per-thread call buffer, frame descriptors and loop pollchecks. Getter and generic entry calls use the emitted ABI.

The collector uses [upstream FUGC marking logic](https://github.com/pizlonator/fil-c/blob/v0.682/libpas/src/libpas/fugc.h) with a new bounded heap and single-mutator root scanning and sweeping. It has 128 slots, a 400-byte maximum payload per slot and 32 global registrations. Each slot owns its capability metadata. The test holds a raw allocation across the first poll without reading its uninitialized header. Four rounds each check a cyclic pair at a compiler safepoint, again through a global and a heap edge, then after dropping the last reference. The suite also checks actual slot reuse and an indirect call. Unsupported features include concurrent marking, weak references, finalizers, general atomics, unrestricted allocation sizes, signals, exception unwinding and ordinary libc. The runtime is specific to the checked-in workload.

The post-switch audit compares QEMU translation-block entry PCs with the linked object ranges. It inspects QEMU's page-table dump independently of the guest log. The exact instruction-fetch fault must report the same address as the native start_kernel breakpoint and error code 0x11. This checks the observed run, not all possible control flow. The high address is selected explicitly for this experiment. There is no automatic conversion of native code. Run only on an isolated emulator.

## Next porting step

[Direct call sites in start_kernel](results/start_kernel.direct.tsv) list a static work queue, including tracer instrumentation, conditional branches and repeated calls. Audit the initial boot task and stack sentinel before attempting set_task_stack_end_magic. Supply a checked representation for init_task, isolate privileged operations in assembly, and keep early memory management independent of the Linux scheduler. Re-run the native trace after each kernel change and advance the NX target only once the next ported region passes the same tests. Interrupt, per-CPU, allocator and scheduling semantics must be addressed before a full kernel boot can succeed.

The pinned source tarball is [Linux 6.12](https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-6.12.tar.xz). The complete local changes, kernel configuration, initramfs source and build scripts accompany this experiment. See kernel/COPYING, kernel/GPL-2.0, kernel/Linux-syscall-note and boot/PAS-LICENSE.txt for licensing.
