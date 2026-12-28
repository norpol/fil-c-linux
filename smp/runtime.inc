/* SPDX-License-Identifier: BSD-2-Clause */
extern flight pizlonated_requests(thread *, const origin *);
extern flight pizlonated_fil_heartbeat(thread *, const origin *);
extern flight pizlonated_fil_publish(thread *, const origin *);
extern flight pizlonated_fil_consume(thread *, const origin *);
uintptr_t fil_saved[FIL_WORKERS];
static struct fil_request *requests_base;
static unsigned swept, scanned, allocated_rounds, boot_reclaimed;

void smp_prime(void)
{
    /* Resolve the only I/O global before releasing secondary CPUs. Its
     * payload is scalar, with no auxiliary roots or lazy pointer stores. */
    flight array = pizlonated_requests(&early_thread, NULL);
    require(array.ptr == array.lower && array.ptr &&
            size_of(object(array.lower)) == sizeof(struct fil_request) * FIL_CPUS);
    requests_base = array.ptr;
    for (unsigned i = 0; i < LANES; i++) {
        lanes[i].tid = i;
        lanes[i].state = ENTERED;
        lanes[i].stack_limit = (void *)(uintptr_t)(FIL_STACKS + FIL_STRIDE * i + 4096);
    }
    boot_reclaimed = swept = reclaimed;
    scanned = frame_roots;
}

static unsigned invoke_id(thread *t, getter get, unsigned id)
{
    flight f = get(t, NULL);
    require(f.lower && f.ptr == f.lower && (flags(object(f.lower)) & SPECIAL) == 128);
    function *fn = f.ptr;
    require(fn->signature == 135 && !t->top && t->state == ENTERED);
    t->cc[0] = id;
    t->cc_aux[0] = 0;
    result rc = fn->entry(t, f.lower, 8);
    require(!rc.exception && rc.bytes == 8 && !t->top && !t->cc_aux[0]);
    return t->cc[0];
}

/* Heap and global pointer mutation occurs only between coordinator grants.
 * Hard IRQ and NAPI callers have independent, non-allocating scalar lanes. */
unsigned smp_dispatch(unsigned cpu, unsigned op)
{
    thread *t = &mutator;
    unsigned long flags_reg, cr3;
    unsigned short cs;
    asm volatile("mov %%cs,%0; mov %%cr3,%1; pushfq; pop %2"
                 : "=r"(cs), "=r"(cr3), "=r"(flags_reg));
    require(!(cs & 3) && !(flags_reg & 512) && cr3 == boot->cr3 && cpu < FIL_CPUS);
    if (op == FIL_IPI || op == FIL_FRAME || op == FIL_SUPER) {
        require(t == &lanes[cpu]);
        if (op == FIL_IPI)
            return invoke_id(t, pizlonated_fil_heartbeat, cpu);
        const struct fil_request *src = (void *)(uintptr_t)(0x40000000 + FIL_MAILBOX + 4096 * cpu);
        struct fil_request *dst = &requests_base[cpu];
        require(src->op == op && src->length <= FIL_BYTES);
        dst->op = op;
        dst->length = src->length;
        for (unsigned i = 0; i < FIL_BYTES; i++)
            dst->data[i] = i < src->length ? src->data[i] : 0;
        return invoke_id(t, op == FIL_FRAME ? pizlonated_fil_receive : pizlonated_fil_ext4_size,
                         cpu);
    }
    if (op == FIL_ALLOCATE || op == FIL_TAKE) {
        require(cpu < FIL_WORKERS && t == &lanes[FIL_CPUS + cpu] && !fil_saved[cpu]);
        return invoke_id(t, op == FIL_ALLOCATE ? pizlonated_fil_publish : pizlonated_fil_consume,
                         cpu);
    }
    require(t == &lanes[FIL_CPUS + FIL_WORKERS] && cpu == FIL_WORKERS);
    for (unsigned i = 0; i < FIL_WORKERS; i++) {
        require(!!lanes[FIL_CPUS + i].top == (op == FIL_SCAN));
        require(!!fil_saved[i] == (op == FIL_SCAN));
    }
    collect();
    if (op == FIL_SCAN) {
        require(live == 4 && frame_roots >= scanned + 2 && reclaimed == swept);
        scanned = frame_roots;
        return live;
    }
    if (op == FIL_PUBLISHED) {
        require(live == 4 && reclaimed == swept);
        return live;
    }
    require(op == FIL_SWEEP && !live && reclaimed == swept + 4);
    swept = reclaimed;
    allocated_rounds++;
    require(reused >= 4 * (allocated_rounds - 1));
    return reclaimed - boot_reclaimed;
}
