/* SPDX-License-Identifier: BSD-2-Clause */
#include "contract.h"
extern flight pizlonated_checked(thread *, const origin *);
extern flight pizlonated_fil_ext4_size(thread *, const origin *);
extern flight pizlonated_fil_receive(thread *, const origin *);

unsigned service_main(void)
{
    static bool ready;
    unsigned short cs;
    unsigned long flags, cr3;
    install_idt();
    asm volatile("mov %%cs,%0; mov %%cr3,%1; pushfq; pop %2" : "=r"(cs), "=r"(cr3), "=r"(flags));
    require(!(cs & 3) && !(flags & 512) && cr3 == boot->cr3 && !mutator.top);
    const struct fil_request *req = (const void *)(boot + 1);
    if (req->op == FIL_START) {
        require(!ready);
        mutator.state = ENTERED;
        mutator.stack_limit = (void *)0x401e0000;
        flight line = pizlonated_bootline(&mutator, NULL);
        require(line.ptr == line.lower && line.lower &&
                size_of(object(line.lower)) == sizeof boot->line);
        for (size_t i = 0; i < sizeof boot->line; i++)
            ((char *)line.ptr)[i] = boot->line[i];
        require(invoke(pizlonated_parse_boot) == 1);
        require(invoke(pizlonated_grow) == 1 && live == 2 && polls == 1);
        collect();
        require(live == 2 && invoke(pizlonated_drop) == 1);
        collect();
        require(!live && cycles == 3 && reclaimed == 2);
#ifdef FIL_SMP
        extern void smp_prime(void);
        smp_prime();
#endif
        ready = true;
        logstr("Fil-C CPL=0 boot runtime ready; cycles=3 reclaimed=2\n");
        return 1;
    }
#ifdef FIL_SMP
    panic("legacy I/O call on SMP");
#else
    require(ready && (req->op == FIL_FRAME || req->op == FIL_SUPER));
    require(req->length <= FIL_BYTES);
    flight data = pizlonated_checked(&mutator, NULL);
    require(data.ptr == data.lower && data.lower && size_of(object(data.lower)) == sizeof(*req));
    struct fil_request *dst = data.ptr;
    dst->op = req->op;
    dst->length = req->length;
    for (unsigned i = 0; i < FIL_BYTES; i++)
        dst->data[i] = i < req->length ? req->data[i] : 0;
    unsigned verdict =
        invoke(req->op == FIL_SUPER ? pizlonated_fil_ext4_size : pizlonated_fil_receive);
    logstr(req->op == FIL_SUPER ? "Fil-C ext4 bytes=" : "Fil-C virtio-rx bytes=");
    number(req->length);
    logstr(" result=");
    number(verdict);
    logstr("\n");
    return verdict;
#endif
}
