/* SPDX-License-Identifier: GPL-2.0-only */
.section .data..page_aligned,"aw"
.balign 4096
.globl fil_blob
fil_blob:
.incbin "fil-boot.bin"
.zero 0x200000 - (. - fil_blob)

.text
.balign 4096
.globl fil_switch
.type fil_switch,@function
fil_switch:
    cli
    cld
    mov %cr4,%rax
    and $-129,%rax       /* Clear PGE to retire even global translations. */
    mov %rax,%cr4
    mov %cr0,%rax
    or $0x10000,%rax     /* Write protection also applies at CPL0. */
    mov %rax,%cr0
    mov $0x40000000,%eax
    mov %rdi,%cr3
    jmp *%rax
.size fil_switch, .-fil_switch
#if defined(CONFIG_EXT4_FS) && defined(CONFIG_VIRTIO_NET)
#include "fil_return.S"
#ifdef CONFIG_SMP
#include "fil_call.S"
#endif
#endif
.balign 4096,0xcc
.section .note.GNU-stack,"",@progbits
