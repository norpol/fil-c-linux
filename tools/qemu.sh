#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/env.sh"
mode=$1
shift
args=()
if [[ -d $prefix/share/seabios ]]; then
    args+=(-L "$prefix/share/qemu" -bios "$prefix/share/seabios/bios-256k.bin")
fi
cmdline="console=ttyS0,115200 earlycon=uart,io,0x3f8,115200 panic=-1 fil.probe=old fil.probe=filc"
case "$mode" in
    reference)
        args+=(-initrd "$root/results/initramfs.cpio.gz")
        cmdline+=" ignore_loglevel initcall_debug trace_clock=global trace_buf_size=2M trace_event=initcall:*,module:module_load,sched:sched_process_exec,sched:sched_process_fork" ;;
    kthread) cmdline+=" fil.thread" ;;
    strict) cmdline+=" fil.strict" ;;
    bounds) cmdline+=" fil.strict fil.bad" ;;
    *) echo "unknown guest" >&2; exit 2 ;;
esac
exec qemu-system-x86_64 -machine pc,accel=tcg -cpu max -smp 1 -m 512M -nodefaults \
    -display none -nic none -no-reboot -monitor none -serial "${FIL_SERIAL:-stdio}" \
    -debugcon "file:$root/results/$mode.debug" -device isa-debug-exit,iobase=0xf4,iosize=0x04 \
    -kernel "$root/results/bzImage" -append "$cmdline" "$@" "${args[@]}"
