#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/env.sh"
mkdir -p "$work" "$root/results"
cd "$work"
archive() {
    local url=$1 file=$2 digest=$3 target=$4
    if [[ ! -f $file ]]; then
        curl -fLsS --retry 3 "$url" -o "$file.part"
        mv "$file.part" "$file"
    fi
    echo "$digest  $file" | sha256sum --check
    if [[ ! -e $target/.unpacked ]]; then
        mkdir -p "$target"
        tar -xf "$file"
        touch "$target/.unpacked"
    fi
}
archive https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-6.12.tar.xz linux-6.12.tar.xz \
    b1a2562be56e42afb3f8489d4c2a7ac472ac23098f1ef1c1e40da601f54625eb linux-6.12
archive https://github.com/pizlonator/fil-c/releases/download/v0.682/filc-0.682-linux-x86_64.tar.xz filc.tar.xz \
    cfa49af8090053dfa1be69656f0ca521f5e5b4e145652f37a33688b096764292 filc-0.682-linux-x86_64
