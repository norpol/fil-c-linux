#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/env.sh"
bash "$root/tools/filc.sh"
cd "$payload"
flags=()
extra=()
if [[ ${FIL_IO:-0} == 1 ]]; then
    flags=(-DFIL_IO -I"$root/drivers")
    extra=(checks.o)
fi
if [[ ${FIL_SMP:-0} == 1 ]]; then
    flags+=(-DFIL_SMP -I"$root/smp")
    extra+=(work.o)
fi
for unit in runtime gc; do
    gcc "${flags[@]}" -O2 -Wall -Werror -fno-strict-aliasing -mno-red-zone -mgeneral-regs-only -ffreestanding \
        -fno-pic -fno-stack-protector -fno-asynchronous-unwind-tables -c "$root/boot/$unit.c" -o "$unit.o"
done
gcc "${flags[@]}" -c "$root/boot/entry.S" -o entry.o
ld --no-undefined -Map=payload.map -T "$root/boot/link.ld" entry.o runtime.o gc.o workload.o cmdline.o "${extra[@]}" -o fil-boot.elf
objcopy -O binary fil-boot.elf "$obj/fil-boot.bin"
objdump -d fil-boot.elf > payload.asm
if grep -E '\-0x[0-9a-f]+\(%rsp\)|%(xmm|ymm|zmm|mm[0-7]|st\b)|\b(syscall|sysenter|sysret)\b' payload.asm; then
    echo "forbidden payload instruction" >&2; exit 1
fi
size fil-boot.elf
cp fil-boot.elf payload.map imports "$output/"
