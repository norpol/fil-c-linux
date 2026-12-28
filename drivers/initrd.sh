#!/bin/bash
set -euo pipefail
export FIL_IO=1
source "$(dirname "$0")/../tools/env.sh"
cd "$root"
INIT_CC=${INIT_CC:-gcc}
args=()
if [[ ${FIL_SMP:-0} == 1 ]]; then
    args=(-D_GNU_SOURCE -DFIL_SMP)
fi
"$INIT_CC" "${args[@]}" -static -Os -Wall -Werror -s -no-pie drivers/init.c -o "$obj/io-init"
cat > "$obj/iofiles" <<EOF
dir /dev 755 0 0
nod /dev/console 600 0 0 c 5 1
dir /mnt 755 0 0
dir /proc 755 0 0
dir /sys 755 0 0
file /init $obj/io-init 755 0 0
EOF
"$obj/usr/gen_init_cpio" -t 1731801600 "$obj/iofiles" | gzip -n > "$output/initramfs.cpio.gz"
