#!/bin/bash
set -euo pipefail
export FIL_SMP=1 FIL_IO=1
source "$(dirname "$0")/../tools/env.sh"
cd "$root"
mkdir -p "$output" "$root/results/drivers"
bash tools/patch.sh
if [[ ! -f $work/build/.config || tools/configure.sh -nt $work/build/.config ]]; then
    FIL_SMP=0 FIL_IO=0 bash tools/configure.sh
fi
if [[ ! -f results/drivers/kernel.config || drivers/config.sh -nt results/drivers/kernel.config ||
      results/kernel.config -nt results/drivers/kernel.config ]]; then
    FIL_SMP=0 bash drivers/config.sh
fi
if [[ ! -f $obj/.config || smp/config.sh -nt $obj/.config || results/drivers/kernel.config -nt $obj/.config ]]; then
    bash smp/config.sh
fi
bash tools/payload.sh
kmake bzImage
cp "$obj/arch/x86/boot/bzImage" "$output"
cp "$obj/.config" "$output/kernel.config"
nm -n "$obj/vmlinux" | grep -E ' (fil_smp_call|fil_ipi|fil_coordinator|fil_owner_loop|start_kernel|ext4_fill_super|virtnet_poll)$' > "$output/kernel.symbols"
nm -n "$output/fil-boot.elf" | grep -E ' (fil_pause|collect|pizlonatedFIP[0-9]+_fil_(receive|ext4_size|heartbeat|publish|consume))$' > "$output/fil.symbols"
