/* SPDX-License-Identifier: BSD-2-Clause */
extern flight pizlonated_requests(thread *, const origin *);
extern flight pizlonated_fil_exchange(thread *, const origin *);
extern flight pizlonated_fil_ticks(thread *, const origin *);
extern flight pizlonated_fil_heartbeat(thread *, const origin *);
extern flight pizlonated_fil_publish(thread *, const origin *);
extern flight pizlonated_fil_consume(thread *, const origin *);
uintptr_t fil_saved[FIL_WORKERS];
static struct fil_request *requests_base;
static unsigned swept;
static unsigned next_phase = FIL_SCAN;

void smp_prime(void)
{
    /* Resolve the only I/O global before releasing secondary CPUs. Its
     * payload is scalar, with no auxiliary roots or lazy pointer stores. */
    flight array = pizlonated_requests(&early_thread, NULL);
    require(array.ptr == array.lower && array.ptr &&
            size_of(object(array.lower)) == sizeof(struct fil_request) * FIL_CPUS);
    requests_base = array.ptr;
    flight exchange = pizlonated_fil_exchange(&early_thread, NULL);
    flight ticks = pizlonated_fil_ticks(&early_thread, NULL);
    require(exchange.ptr && exchange.ptr == exchange.lower &&
            size_of(object(exchange.lower)) == sizeof(void *) * FIL_WORKERS);
    require(ticks.ptr && ticks.ptr == ticks.lower &&
            size_of(object(ticks.lower)) == sizeof(unsigned) * FIL_WORKERS);
    require(filc_object_ensure_aux_ptr_outline(&early_thread, object(exchange.lower)));
    for (unsigned i = 0; i < LANES; i++) {
        lanes[i].tid = i;
        lanes[i].state = ENTERED;
        lanes[i].stack_limit = (void *)(uintptr_t)(FIL_STACKS + FIL_STRIDE * i + 4096);
    }
    swept = reclaimed;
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

/* Each owner reserves slots only in its own bank. Completions separate
 * allocation, publication and consumption from all three collection phases.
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
    require(t == &lanes[FIL_CPUS + FIL_WORKERS] && cpu == FIL_WORKERS && op == next_phase);
    for (unsigned i = 0; i < FIL_WORKERS; i++) {
        require(!!lanes[FIL_CPUS + i].top == (op == FIL_SCAN));
        require(!!fil_saved[i] == (op == FIL_SCAN));
    }
    collect();
    if (op == FIL_SCAN) {
        require(live == 4 && reclaimed == swept);
        next_phase = FIL_PUBLISHED;
        return live;
    }
    if (op == FIL_PUBLISHED) {
        require(live == 4 && reclaimed == swept);
        next_phase = FIL_SWEEP;
        return live;
    }
    require(op == FIL_SWEEP && !live && reclaimed == swept + 4);
    unsigned retired = reclaimed - swept;
    swept = reclaimed;
    next_phase = FIL_SCAN;
    return retired | (finish_allocation_round() ? FIL_SWEEP_CONCURRENT : 0);
}
