// SPDX-License-Identifier: BSD-2-Clause
/* Host fixture for the parked frame scanner. Compile with the collector in
 * this translation unit to exercise the actual mark stack and slot state. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

#include "../boot/gc.c"

thread lanes[LANES], early_thread;
uintptr_t fil_saved[FIL_WORKERS];

_Noreturn void panic(const char *reason)
{
    fprintf(stderr, "collector panic: %s\n", reason);
    exit(42);
}

void fil_pause(unsigned id)
{
    fprintf(stderr, "unexpected park of worker %u\n", id);
    exit(2);
}

/* Preserve the guest address checks without replacing any host mappings. */
static void *map_guest(uintptr_t address, size_t length)
{
    void *p = mmap((void *)address, length, PROT_READ | PROT_WRITE,
                   MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
    if (p == MAP_FAILED) {
        perror("mapping synthetic guest memory");
        exit(2);
    }
    if ((uintptr_t)p != address) {
        fprintf(stderr, "guest range already occupied\n");
        exit(2);
    }
    return p;
}

int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    const char *test = argv[1];
    origin *site = map_guest(0x40010000, 4096);
    function_origin *fo = (function_origin *)(site + 1);
    site->base = &fo->base;
    fo->base.count = 1;
    map_guest(FIL_STACKS + FIL_CPUS * FIL_STRIDE, FIL_WORKERS * FIL_STRIDE);

    filc_object *o = reserve_slot();
    o->upper = (char *)(o + 1) + 16;
    o->aux = 0;
    for (unsigned i = 0; i < FIL_WORKERS; i++) {
        thread *t = &lanes[FIL_CPUS + i];
        t->tid = FIL_CPUS + i;
        uintptr_t top = FIL_STACK_TOP(t->tid);
        fil_saved[i] = top - 1032;
        t->top = (void *)(top - 512);
        t->top->site = site;
        t->top->lower[0] = o + 1;
        if (!strcmp(test, "shared-aux") || !strcmp(test, "aux-overrun")) {
            stack_aux *aux = (void *)(top - 128);
            fo->auxes = 1;
            t->top->lower[0] = aux;
            aux->count = !strcmp(test, "aux-overrun") ? 32 : 1;
            aux->lower[0] = o + 1;
        }
    }

    thread *first = &lanes[FIL_CPUS], *second = first + 1;
    frame *f = first->top;
    if (!strcmp(test, "wrong-lane"))
        first->top = second->top;
    else if (!strcmp(test, "parent-cycle"))
        f->parent = f;
    else if (!strcmp(test, "misaligned-sp"))
        fil_saved[0]++;
    else if (!strcmp(test, "stack-guard"))
        fil_saved[0] = FIL_STACKS + FIL_CPUS * FIL_STRIDE + 8;
    else if (!strcmp(test, "bad-origin"))
        f->site = (void *)0x1000;
    else if (!strcmp(test, "inline-cycle")) {
        inline_frame *in = (inline_frame *)(fo + 1);
        in->base.count = UINT32_MAX;
        in->parent.base = site->base = &in->base;
    } else if (!strcmp(test, "frame-overrun"))
        fo->base.count = 64;
    else if (!strcmp(test, "empty-roots"))
        f->lower[0] = NULL;
    else if (!strcmp(test, "active-allocator"))
        active_owners = 1;
    else if (strcmp(test, "shared") && strcmp(test, "shared-aux") && strcmp(test, "aux-overrun"))
        return 2;

    /* Both workers visit the object. Only the first visit marks it. */
    collect();
    if (frame_roots != 1 || live != 1 || reclaimed)
        return 1;
    first->top = second->top = NULL;
    fil_saved[0] = fil_saved[1] = 0;
    collect();
    return live || reclaimed != 1;
}
