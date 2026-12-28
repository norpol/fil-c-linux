#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$linux"
copy_changed() {
    if ! cmp -s "$1" "$2"; then
        cp "$1" "$2"
    fi
}
if ! patch --dry-run --reverse -p1 --force < "$root/kernel/linux-6.12.patch" >/dev/null 2>&1; then
    patch --batch --forward -p1 < "$root/kernel/linux-6.12.patch"
fi
grep -q 'fil_early();' arch/x86/kernel/head64.c
grep -q 'fil_bridge.o' arch/x86/kernel/Makefile
copy_changed "$root/kernel/handoff.c" arch/x86/kernel/fil_handoff.c
copy_changed "$root/kernel/bridge.S" arch/x86/kernel/fil_bridge.S

copy_changed "$root/smp/kernel.inc" arch/x86/kernel/fil_smp.inc
copy_changed "$root/smp/call.S" arch/x86/kernel/fil_call.S
copy_changed "$root/smp/ops.h" arch/x86/kernel/fil_ops.h
copy_changed "$root/drivers/adapter.inc" arch/x86/kernel/fil_adapter.inc
copy_changed "$root/drivers/return.S" arch/x86/kernel/fil_return.S
copy_changed "$root/drivers/contract.h" include/linux/fil_io.h
if [[ ${FIL_IO:-0} == 1 ]]; then
    if ! patch --dry-run --reverse -p1 --force < "$root/drivers/hooks.patch" >/dev/null 2>&1; then
        patch --batch --forward -p1 < "$root/drivers/hooks.patch"
    fi
fi
