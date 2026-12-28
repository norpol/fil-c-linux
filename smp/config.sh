#!/bin/bash
set -euo pipefail
export FIL_SMP=1 FIL_IO=1
source "$(dirname "$0")/../tools/env.sh"
mkdir -p "$obj"
cp "$root/results/drivers/kernel.config" "$obj/.config"
cd "$obj"
"$linux/scripts/config" -e SMP --set-val NR_CPUS 4 -e X86_MPPARSE -e ACPI -e HIGH_RES_TIMERS -e PROC_FS -e DEVTMPFS -e POSIX_TIMERS -e FUTEX -e EVENTFD -d HOTPLUG_CPU -d NUMA -d RANDOMIZE_BASE -d RELOCATABLE -d X86_5LEVEL -d MITIGATION_PAGE_TABLE_ISOLATION
kmake olddefconfig
for key in SMP X86_LOCAL_APIC ACPI VIRTIO_BLK VIRTIO_NET VIRTIO_PCI EXT4_FS BLOCK INET NET PROC_FS; do
    grep -qx "CONFIG_$key=y" .config || { echo "missing $key"; exit 1; }
done
grep -qx 'CONFIG_NR_CPUS=4' .config
