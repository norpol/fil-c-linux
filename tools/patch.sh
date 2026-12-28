#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$linux"
if ! patch --dry-run --reverse -p1 --force < "$root/kernel/linux-6.12.patch" >/dev/null 2>&1; then
    patch --batch --forward -p1 < "$root/kernel/linux-6.12.patch"
fi
grep -q 'fil_early();' arch/x86/kernel/head64.c
grep -q 'fil_bridge.o' arch/x86/kernel/Makefile
cp "$root/kernel/handoff.c" arch/x86/kernel/fil_handoff.c
cp "$root/kernel/bridge.S" arch/x86/kernel/fil_bridge.S

cp "$root/smp/kernel.inc" arch/x86/kernel/fil_smp.inc
cp "$root/smp/call.S" arch/x86/kernel/fil_call.S
cp "$root/smp/ops.h" arch/x86/kernel/fil_ops.h
cp "$root/drivers/adapter.inc" arch/x86/kernel/fil_adapter.inc
cp "$root/drivers/return.S" arch/x86/kernel/fil_return.S
cp "$root/drivers/contract.h" include/linux/fil_io.h
if [[ ${FIL_IO:-0} == 1 ]]; then
    if ! patch --dry-run --reverse -p1 --force < "$root/drivers/hooks.patch" >/dev/null 2>&1; then
        patch --batch --forward -p1 < "$root/drivers/hooks.patch"
    fi
fi
