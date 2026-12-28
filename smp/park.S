/* SPDX-License-Identifier: BSD-2-Clause */
#include "ops.h"
.org 256
.globl fil_dispatch
fil_dispatch:
    cmp $FIL_RESUME,%esi
    jne smp_dispatch
    /* Only the pinned owner can resume, on the same stack. The high
     * bridge just installed a fresh return address and host stack anchor. */
    cmp $FIL_WORKERS,%edi
    jae fault_other
    mov %edi,%edi
    mov fil_saved(,%rdi,8),%rax
    /* Validate the incoming bridge stack, then the suspended stack.
     * The saved SP points at six registers followed by the poll return. */
    imul $FIL_STRIDE,%edi,%ecx
    lea FIL_STACK_TOP(FIL_CPUS)-24(%rcx),%rdx
    cmp %rdx,%rsp
    jne fault_other
    lea 24-FIL_STRIDE+4096(%rdx),%rcx
    cmp %rcx,%rax
    jb fault_other
    lea -56(%rdx),%rcx
    cmp %rcx,%rax
    ja fault_other
    mov %eax,%ecx
    and $15,%ecx
    cmp $8,%ecx
    jne fault_other
    cmpq $0x40000000,48(%rax)
    jb fault_other
    cmpq $0x40010000,48(%rax)
    jae fault_other
    movq $0,fil_saved(,%rdi,8)
    mov %rax,%rsp
    pop %r15
    pop %r14
    pop %r13
    pop %r12
    pop %rbx
    pop %rbp
    ret

/* Temporarily return to the native task from the slow compiler poll.
 * The dormant frame chain stays intact and mapped for the collector. */
.globl fil_pause
fil_pause:
    push %rbp
    push %rbx
    push %r12
    push %r13
    push %r14
    push %r15
    mov %edi,%edi
    cmp $FIL_WORKERS,%edi
    jae fault_other
    cmpq $0,fil_saved(,%rdi,8)
    jne fault_other
    mov %rsp,fil_saved(,%rdi,8)
    imul $FIL_STRIDE,%edi,%edi
    lea FIL_STACK_TOP(FIL_CPUS)-24(%rdi),%rsp
    mov $FIL_PARKED,%eax
    ret
