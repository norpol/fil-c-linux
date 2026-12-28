#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/env.sh"
mkdir -p "$payload"
cd "$payload"
# Compile the complete upstream function bodies with a freestanding include shim.
{
    echo 'typedef unsigned char u8;'
    echo '#define NULL ((void *)0)'
    echo '#define fallthrough __attribute__((fallthrough))'
    echo '#define IS_ENABLED(option) 0'
    grep "^#define COMMAND_LINE_SIZE" "$linux/arch/x86/include/asm/setup.h"
    echo 'extern char builtin_cmdline[COMMAND_LINE_SIZE]; extern int builtin_cmdline_added;'
    sed '/^#include/d' "$linux/arch/x86/lib/cmdline.c"
} > cmdline.c
units=(cmdline workload)
extra=()
if [[ ${FIL_SMP:-0} == 1 ]]; then
    units+=(work)
    extra=(-DFIL_SMP -I"$root/smp")
fi
if [[ ${FIL_IO:-0} == 1 ]]; then
    units+=(checks)
    # Match the little-endian definition of the kernel Ethernet helper.
    {
        echo 'typedef unsigned short __be16, u16; typedef _Bool bool;'
        echo '#define __force'
        echo '#define htons(x) __builtin_bswap16(x)'
        grep '^#define ETH_P_802_3_MIN' "$linux/include/uapi/linux/if_ether.h" | cut -d '/' -f1
        sed -n '/^static inline bool eth_proto_is_802_3(/,/^}/p' "$linux/include/linux/etherdevice.h"
    } > ether-check.h
fi
for name in "${units[@]}"; do
    src="$root/boot/$name.c"
    [[ $name == cmdline ]] && src=cmdline.c
    [[ $name == checks ]] && src="$root/drivers/checks.c"
    [[ $name == work ]] && src="$root/smp/work.c"
    "$filcc" "${extra[@]}" -I"$payload" -O2 -ffreestanding -nostdinc -fno-stack-protector -fno-pic -mno-red-zone \
        -mgeneral-regs-only -fno-vectorize -fno-slp-vectorize -S -emit-llvm "$src" -o "$name.raw.ll"
    python3 "$root/tools/ir.py" "$name.raw.ll" > "$name.ll"
    "$filcc" -cc1 -x ir -disable-llvm-passes -emit-obj -O2 "$name.ll" -o "$name.o"
done
nm -u "${units[@]/%/.o}" > imports
