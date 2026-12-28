/* SPDX-License-Identifier: GPL-2.0-only */
/* Called with IRQs masked. The private root mirrors the Linux upper half.
 * Keep Linux's GDT, IDT, GS, TSS and IST stacks throughout this transition.
 * Arguments: root, cpu, operation, top of private stack. */
.globl fil_smp_call
.type fil_smp_call,@function
fil_smp_call:
    push %rbp
    push %rbx
    push %r12
    push %r13
    push %r14
    push %r15
    mov %cr3,%rax
    push %rax
    mov %rsp,%r8
    mov %rdi,%cr3
    mov %rcx,%rsp
    sub $16,%rsp
    mov %r8,8(%rsp)
    mov %esi,%edi
    mov %edx,%esi
    mov $0x40000100,%eax
    call *%rax
    mov 8(%rsp),%rsp
    pop %rcx
    mov %rcx,%cr3
    pop %r15
    pop %r14
    pop %r13
    pop %r12
    pop %rbx
    pop %rbp
    ret
.size fil_smp_call, .-fil_smp_call
