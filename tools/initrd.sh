#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/env.sh"
gcc -Os -ffreestanding -fno-stack-protector -static -nostdlib -no-pie -s "$root/kernel/init.c" -o "$work/init"
cat > "$work/files" <<LIST
dir /dev 755 0 0
nod /dev/console 600 0 0 c 5 1
dir /trace 755 0 0
file /init $work/init 755 0 0
file /test_module.ko $obj/lib/test_module.ko 644 0 0
LIST
"$obj/usr/gen_init_cpio" -t 1731801600 "$work/files" | gzip -n > "$root/results/initramfs.cpio.gz"
