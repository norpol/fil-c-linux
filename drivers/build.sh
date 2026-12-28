#!/bin/bash
set -euo pipefail
export FIL_IO=1
source "$(dirname "$0")/../tools/env.sh"
cd "$root"
mkdir -p "$output"
bash tools/patch.sh
if [[ ! -f $root/results/kernel.config || ! -f $work/build/.config || tools/configure.sh -nt $work/build/.config ]]; then
    FIL_IO=0 bash tools/configure.sh
fi
if [[ ! -f $obj/.config || drivers/config.sh -nt $obj/.config || results/kernel.config -nt $obj/.config ]]; then
    bash drivers/config.sh
fi
bash tools/payload.sh
kmake bzImage
cp "$obj/arch/x86/boot/bzImage" "$output"
cp "$obj/.config" "$output/kernel.config"
nm -n "$obj/vmlinux" | grep -E ' (fil_switch|fil_borrow|fil_io_call|fil_early|start_kernel|ext4_fill_super|virtnet_poll)$' > "$output/kernel.symbols"
nm -n "$output/fil-boot.elf" | grep -E ' (fil_service|service_main|pizlonatedFIP[0-9]+_fil_(receive|ext4_size))$' > "$output/fil.symbols"
