#!/bin/bash
set -eo pipefail
mkdir -p .work
ln -s "$linuxArchive" .work/linux-6.12.tar.xz
ln -s "$filArchive" .work/filc.tar.xz
bash tools/fetch.sh
if [[ -n ${NIX_CC:-} ]]; then
    unset src
    patchShebangs .work/linux-6.12/scripts .work/linux-6.12/arch/x86/tools
    patchelf --set-interpreter "$(cat "$NIX_CC/nix-support/dynamic-linker")" \
        --set-rpath "$glibcLib/lib" .work/filc-0.682-linux-x86_64/build/bin/clang-20
fi
if [[ ${FIL_SMP:-0} == 1 ]]; then
    bash smp/build.sh
    profile=smp
else
    bash drivers/build.sh
    profile=drivers
fi
bash drivers/initrd.sh
mkdir -p "$out"
cp -R "results/$profile/." "$out/"
