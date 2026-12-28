/* SPDX-License-Identifier: GPL-2.0-only */
#include <linux/fil_io.h>
#if defined(CONFIG_SMP) || defined(CONFIG_X86_5LEVEL) || defined(CONFIG_RANDOMIZE_BASE)
#error "Fil I/O is only for the laboratory UP kernel with fixed addresses"
#endif
bool fil_io_active;
extern unsigned fil_borrow(unsigned long cr3);
static unsigned long service_cr3;

unsigned fil_io_call(unsigned op, const void *input, unsigned length)
{
    struct handoff *h = (void *)(fil_blob + 0x1ff000);
    struct fil_request *req = (void *)(h + 1);
    unsigned long irq_flags;
    unsigned result;

    BUILD_BUG_ON(sizeof(*h) + sizeof(*req) > 4096);
    if (!fil_io_active || length > FIL_BYTES)
        return 0;
    preempt_disable();
    local_irq_save(irq_flags);
    req->op = op;
    req->length = length;
    if (length)
        memcpy(req->data, input, length);
    result = fil_borrow(service_cr3);
    local_irq_restore(irq_flags);
    preempt_enable();
    return result;
}

static void __init fil_start_service(void)
{
    /* The high native sentinel is only needed in the strict boot. Remove
     * it here since Linux will free the corresponding init text later. */
    unsigned long target = (unsigned long)start_kernel;
    unsigned long trampoline = (unsigned long)fil_switch;
    struct handoff *h = (void *)(fil_blob + 0x1ff000);
    unsigned i = IDX(target, 21) == IDX(trampoline, 21) ? 6 : 7;

    prepare(0);
    tables[i][IDX(target, 12)] = 0;
    service_cr3 = h->cr3;
    fil_io_active = true;
    if (fil_io_call(FIL_START, NULL, 0) != 1) {
        mark("service startup failed\n");
        for (;;)
            asm volatile("hlt");
    }
    mark("returned from Fil-C before start_kernel\n");
}
