root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
work=$root/.work
linux=$work/linux-6.12
obj=$work/build
payload=$work/payload
output=$root/results
if [[ ${FIL_IO:-0} == 1 ]]; then
    obj=$work/io-build
    payload=$work/io-payload
    output=$root/results/drivers
fi
prefix=$work/local/usr
lib=$prefix/lib/x86_64-linux-gnu
filcc=$work/filc-0.682-linux-x86_64/build/bin/clang
export PATH="$prefix/bin:$prefix/sbin:$PATH"
if test -x "$prefix/bin/m4"; then
    export M4="$prefix/bin/m4"
fi
if test -x "$prefix/bin/bison"; then
    export BISON_PKGDATADIR="$prefix/share/bison"
fi
export LD_LIBRARY_PATH="$lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export LIBRARY_PATH="$lib${LIBRARY_PATH:+:$LIBRARY_PATH}"
export HOSTCFLAGS="-I$prefix/include"
export KBUILD_BUILD_USER=filinux KBUILD_BUILD_HOST=tcg KBUILD_BUILD_TIMESTAMP="2024-11-17 00:00:00 UTC" KBUILD_BUILD_VERSION=1
export LC_ALL=C
kmake() { make -C "$linux" O="$obj" ARCH=x86_64 -j"${JOBS:-4}" "$@"; }
if [[ ${FIL_SMP:-0} == 1 ]]; then
    obj=$work/smp-build
    payload=$work/smp-payload
    output=$root/results/smp
fi
