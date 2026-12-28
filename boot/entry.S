/* SPDX-License-Identifier: BSD-2-Clause */
.section .text.entry,"ax"
.globl fil_entry
fil_entry:
    mov $0x401ff000,%esp
    xor %ebp,%ebp
    lgdt gdtr(%rip)
    call boot_main
    ud2
.globl fault14
fault14:
    mov %cr2,%rdi
    mov (%rsp),%rsi
    mov 8(%rsp),%rdx
    and $-16,%rsp
    call page_fault
    ud2
.globl fault_other
fault_other:
    mov $0x401ff000,%esp
    call unexpected
    ud2
.globl filc_stack_overflow_failure
filc_stack_overflow_failure:
    mov $0x401ff000,%esp
    call overflow
    ud2
#ifdef FIL_IO
.org 128
.globl fil_service
fil_service:
    lgdt gdtr(%rip)
    jmp service_main
#endif
#ifdef FIL_SMP
#include "park.S"
#endif
.section .rodata
.balign 8
gdt:
    .quad 0,0,0x00af9b000000ffff,0x00cf93000000ffff
gdtr:
    .short 31
    .quad gdt
.section .note.GNU-stack,"",@progbits
