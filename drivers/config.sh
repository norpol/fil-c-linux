#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/../tools/env.sh"
obj=$work/io-build
mkdir -p "$obj"
cp "$root/results/kernel.config" "$obj/.config"
cd "$obj"
"$linux/scripts/config" -e BLOCK -e PCI -e PCI_DIRECT -e VIRTIO_MENU -e VIRTIO_PCI -e VIRTIO_PCI_LEGACY \
    -e BLK_DEV -e VIRTIO_BLK -e EXT4_FS -e NET -e UNIX -e PACKET -e INET -e NETDEVICES \
    -e NET_CORE -e VIRTIO_NET -e TMPFS -e SHMEM -e MULTIUSER -e POSIX_TIMERS -e FUTEX -e EPOLL \
    -e FILE_LOCKING -e PRINTK_TIME -e DEVTMPFS -e SYSFS -e PROC_FS -d IPV6 -d ETHERNET -d WLAN -d WIRELESS \
    -d NETFILTER -d SCSI -d ATA -d SMP -d RANDOMIZE_BASE -d RELOCATABLE -d X86_5LEVEL
kmake olddefconfig
for key in VIRTIO_BLK VIRTIO_NET VIRTIO_PCI EXT4_FS BLOCK INET NET PACKET; do
    grep -qx "CONFIG_$key=y" .config || { echo "missing $key"; exit 1; }
done
cp .config "$root/results/drivers/kernel.config"
