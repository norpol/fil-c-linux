/* SPDX-License-Identifier: GPL-2.0-only */
/* Included inside the single high executable bridge page. The kernel caller
 * owns the maskable IRQ/preemption guard. No calls on the original stack
 * between the two CR3 writes. QEMU single-CPU experiment only. */
.globl fil_borrow
.type fil_borrow,@function
fil_borrow:
    push %r12
    push %r13
    push %r14
    push %r15
    sub $32,%rsp
    sgdt (%rsp)
    sidt 16(%rsp)
    mov %rsp,%r12
    mov %cr3,%r13
    mov %cr4,%r14
    mov %cr0,%r15
    mov %r14,%rax
    and $-129,%rax
    mov %rax,%cr4
    mov %r15,%rax
    or $0x10000,%rax
    mov %rax,%cr0
    cld
    mov $0x40000080,%eax
    mov %rdi,%cr3
    mov $0x401ff000,%esp
    call *%rax
    mov %r13,%cr3
    mov %r12,%rsp
    mov %r14,%cr4
    mov %r15,%cr0
    lgdt (%rsp)
    lidt 16(%rsp)
    add $32,%rsp
    pop %r15
    pop %r14
    pop %r13
    pop %r12
    ret
.size fil_borrow, .-fil_borrow
