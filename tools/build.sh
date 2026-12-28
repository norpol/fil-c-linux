#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$root"
mkdir -p results
bash tools/patch.sh
if [[ ! -f $obj/.config || tools/configure.sh -nt $obj/.config ]]; then
    bash tools/configure.sh
fi
cp "$obj/.config" results/kernel.config
bash tools/payload.sh
kmake bzImage modules
cp "$obj/arch/x86/boot/bzImage" results
bash tools/initrd.sh
{
    echo "Linux v6.12 adc218676eef25575469234709c2d87185ca223a"
    echo "Fil-C release archive v0.682"
    "$filcc" --version
    gcc --version | sed -n '1p'
    ld --version | sed -n '1p'
    qemu-system-x86_64 --version
    sha256sum .work/linux-6.12.tar.xz .work/filc.tar.xz results/{bzImage,fil-boot.elf,initramfs.cpio.gz,kernel.config}
} > results/build.txt
