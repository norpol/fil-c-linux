#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/env.sh"
mkdir -p "$obj"
if [[ -f "$lib/libelf.a" && ! -e "$lib/libelf.so.1" ]]; then
    ln -s /usr/lib/x86_64-linux-gnu/libelf.so.1 "$lib/libelf.so.1"
fi
kmake tinyconfig
cd "$obj"
"$linux/scripts/config" -e 64BIT -e PRINTK -e TTY -e SERIAL_8250 -e SERIAL_8250_CONSOLE \
    -e BLK_DEV_INITRD -e RD_GZIP -e BINFMT_ELF -e PROC_FS -e SYSFS -e DEVTMPFS \
    -e MODULES -e RUNTIME_TESTING_MENU -m TEST_LKM -e DEBUG_KERNEL -e KALLSYMS -e FTRACE -e FUNCTION_TRACER \
    -e DEBUG_FS -e TRACING -e TRACEPOINTS -e HIGH_RES_TIMERS -e KERNEL_GZIP -d KERNEL_XZ \
    -d SMP -d RANDOMIZE_BASE -d RELOCATABLE -d X86_5LEVEL \
    -d EFI -d ACPI -d PCI -d NET -d BLOCK -d VGA_CONSOLE -d VT -d FB -d UNWINDER_ORC \
    -e UNWINDER_GUESS -d X86_KERNEL_IBT -d SECURITY -d STACKPROTECTOR -d MODULE_COMPRESS
kmake olddefconfig
for key in 64BIT MODULES TTY PRINTK FTRACE TRACING SERIAL_8250_CONSOLE BLK_DEV_INITRD BINFMT_ELF KALLSYMS; do
    grep -qx "CONFIG_$key=y" .config || { echo "missing $key"; exit 1; }
done
grep -qx 'CONFIG_TEST_LKM=m' .config
cp .config "$root/results/kernel.config"
