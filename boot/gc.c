// SPDX-License-Identifier: BSD-2-Clause
/* Cooperative port of the FUGC strong-reference path.
 * See PAS-LICENSE.txt and marker.h. No background allocation or sweeping.
 */
#include "abi.h"

enum { SLOTS = 128, GLOBALS = 32 };
struct slot {
    filc_object header;
    unsigned char payload[400];
    void *aux[50];
    bool allocated, marked, used;
} __attribute__((aligned(16)));
static struct slot heap[SLOTS];
static filc_object *globals[GLOBALS];
#ifdef FIL_SMP
#define MAX_GLOBAL 8192
#else
#define MAX_GLOBAL 2048
#endif
static void *global_aux[GLOBALS][MAX_GLOBAL / 8];
static unsigned n_global;
/* A raw allocation may be rooted before its header is initialized. */
static filc_object *allocation_roots[8];
static unsigned n_alloc;
unsigned cycles, live, reclaimed, reused, polls, frame_roots, heap_edges;
unsigned filc_current_marking_state;
#ifdef FIL_SMP
enum { BANK_SIZE = SLOTS / FIL_WORKERS };
_Static_assert(FIL_WORKERS == 2 && BANK_SIZE == 64, "two 64-slot heap banks");

/* The active bit spans an owner's first allocator entry through its compiler
 * poll. No worker waits for its peer. Only the collector reads both records,
 * after the Linux completion barrier. Bootstrap uses the original allocator. */
static unsigned active_owners;
static struct owner_stats {
    unsigned reserved, polls, reused, rounds;
    bool overlapped;
} __attribute__((aligned(64))) banks[FIL_WORKERS];

static unsigned owner_id(thread *t)
{
    unsigned id = t->tid - FIL_CPUS;
    require(id < FIL_WORKERS && t == &lanes[FIL_CPUS + id]);
    return id;
}

unsigned finish_allocation_round(void)
{
    unsigned overlap = 0;
    require(!__atomic_load_n(&active_owners, __ATOMIC_ACQUIRE));
    for (unsigned i = 0; i < FIL_WORKERS; i++) {
        struct owner_stats *s = &banks[i];
        require(s->reserved == 2 && s->polls == 1);
        if (s->rounds)
            require(s->reused == 2);
        overlap += s->overlapped;
        s->reserved = s->polls = s->reused = 0;
        s->overlapped = false;
        s->rounds++;
    }
    require(overlap <= 1);
    return overlap;
}
#endif

static struct slot *lookup(filc_object *o)
{
    uintptr_t off = (uintptr_t)o - (uintptr_t)heap;
    require(off < sizeof heap && off % sizeof(struct slot) == 0);
    struct slot *s = &heap[off / sizeof(struct slot)];
    require(s->allocated);
    return s;
}

static filc_object *reserve_slot(void)
{
    unsigned first = 0, limit = SLOTS;
    unsigned *reuse_counter = &reused;
#ifdef FIL_SMP
    thread *t = &mutator;
    if (t != &early_thread) {
        unsigned id = owner_id(t);
        struct owner_stats *b = &banks[id];
        first = id * BANK_SIZE;
        limit = first + BANK_SIZE;
        reuse_counter = &b->reused;
        require(b->reserved < 2 && !b->polls && !filc_current_marking_state);
        if (!b->reserved++) {
            unsigned prior = __atomic_fetch_or(&active_owners, 1u << id, __ATOMIC_ACQ_REL);
            require(!(prior & (1u << id)));
            b->overlapped = prior != 0;
            /* Check that the previous sweep freed this entire bank. */
            for (unsigned i = first; i < limit; i++)
                require(!heap[i].allocated && !heap[i].marked);
        }
    }
#endif
    for (unsigned i = first; i < limit; i++) {
        struct slot *s = &heap[i];
        if (s->allocated)
            continue;
        if (s->used)
            (*reuse_counter)++;
        s->allocated = s->used = true;
        for (unsigned j = 0; j < COUNT(s->aux); j++)
            s->aux[j] = NULL;
        return &s->header;
    }
    panic("heap exhausted before a safepoint");
}

/* FilPizlonator initializes upper, aux and payload immediately after this
 * returns. Never collect until a subsequent compiler safepoint. */
void *verse_local_allocator_allocate(void *allocator)
{
    uintptr_t off = (uintptr_t)allocator - (uintptr_t)mutator.allocators;
    require(off < sizeof mutator.allocators && !(off % 208) && off >= 208);
#ifdef FIL_SMP
    /* The two-node workload uses Fil-C's 32-byte object class. Never
     * silently accept a new size class whose writes could exceed a slot. */
    if (&mutator != &early_thread)
        require(off == 2 * sizeof mutator.allocators[0]);
#endif
    mutator.state |= REQUESTED;
    return reserve_slot();
}

void hold_uninitialized(void)
{
    require(n_alloc < COUNT(allocation_roots));
    filc_object *o = reserve_slot();
    /* Deliberately invalid header. Scanning outgoing references here is a bug. */
    o->aux = UINTPTR_MAX;
    allocation_roots[n_alloc++] = o;
}

void abandon_uninitialized(void)
{
    require(n_alloc && lookup(allocation_roots[n_alloc - 1])->allocated);
    allocation_roots[--n_alloc] = NULL;
}

bool filc_global_initialization_start(thread *t, const origin *site, flight *cache, filc_object *o)
{
    require(t == &mutator && (flags(o) & GLOBAL) && size_of(o) <= MAX_GLOBAL);
#ifdef FIL_SMP
    require(t == &early_thread);
#endif
    if (site && t->top)
        t->top->site = site;
    if (cache->lower)
        return false;
    require(n_global < GLOBALS);
    globals[n_global++] = o;
    /* Only scalar/zero initialized globals occur in this image. */
    *cache = (flight){o + 1, o + 1};
    return true;
}
void filc_global_initialization_end(thread *t)
{
    require(t == &mutator);
}

void **filc_object_ensure_aux_ptr_outline(thread *t, filc_object *o)
{
    require(t == &mutator && !(flags(o) & (READONLY | FREE | SPECIAL)));
    if (aux_of(o))
        return aux_of(o);
    void **aux = NULL;
    if (flags(o) & GLOBAL) {
#ifdef FIL_SMP
        require(t == &early_thread);
#endif
        for (unsigned i = 0; i < n_global; i++)
            if (globals[i] == o)
                aux = global_aux[i];
    } else {
        require(size_of(o) <= 400);
        aux = lookup(o)->aux;
    }
    require(aux && !((uintptr_t)aux & ~MASK));
    o->aux |= (uintptr_t)aux;
    return aux;
}

/* The volatile callback slot is read or written atomically with respect
 * to the active heap owner. There are no concurrent readers. */
static void **pointer_slot(flight p, bool writing)
{
    filc_object *o = object(p.lower);
    uintptr_t off = (uintptr_t)p.ptr - (uintptr_t)p.lower;
    require(o && !(flags(o) & (FREE | SPECIAL | (writing ? READONLY : 0))) && !(off % 8) &&
            size_of(o) >= 8 && off <= size_of(o) - 8 && aux_of(o));
    return aux_of(o) + off / 8;
}
void filc_store_ptr_atomic_outline(thread *t, flight arg, flight value)
{
    require(t == &mutator);
    *pointer_slot(arg, true) = value.lower;
    *(void **)arg.ptr = value.ptr;
}
flight filc_load_ptr_atomic_with_manual_tracking_outline(flight arg)
{
    void *lower = *pointer_slot(arg, false);
    return (flight){*(void **)arg.ptr, lower};
}
void filc_store_barrier_for_lower_slow(thread *t, void *lower)
{
    (void)t;
    (void)lower;
    panic("unexpected concurrent store during STW");
}

typedef struct {
    filc_object *items[SLOTS + GLOBALS];
    unsigned count;
} filc_mark_stack;
typedef unsigned filc_object_flags;
#define FILC_OBJECT_FLAG_GLOBAL GLOBAL
#define FILC_OBJECT_FLAGS_SPECIAL_MASK SPECIAL
#define FILC_OBJECT_FLAG_WEAK_KEY 32
#define PAS_ALWAYS_INLINE inline __attribute__((always_inline))
#define PAS_ASSERT require
#define pas_log(...) ((void)0)
static inline unsigned filc_aux_get_flags(uintptr_t a)
{
    return a >> 48;
}
static inline uintptr_t filc_aux_get_ptr(uintptr_t a)
{
    return a & MASK;
}
static inline void *filc_object_mark_base_with_flags(filc_object *o, unsigned f)
{
    require(!f); /* no special, aligned, weak or explicitly freed heap objects */
    return o;
}
static inline bool verse_heap_set_is_marked_relaxed(void *base, bool marked)
{
    struct slot *s = lookup(base);
    bool changed = s->marked != marked;
    s->marked = marked;
    return changed;
}
static inline void filc_mark_stack_push(filc_mark_stack *stack, filc_object *o)
{
    require(stack->count < COUNT(stack->items));
    stack->items[stack->count++] = o;
}
#include "marker.h"

#ifdef FIL_SMP
static void checked_range(const void *p, size_t bytes, uintptr_t low, uintptr_t high)
{
    uintptr_t addr = (uintptr_t)p;
    require(!(addr & 7) && addr >= low && addr <= high && bytes <= high - addr);
}
#endif

static unsigned scan_frames(filc_mark_stack *stack, thread *owner)
{
    unsigned visited = 0;
#ifdef FIL_SMP
    uintptr_t low = 0, high = 0, next = 0;
    if (owner != &early_thread && owner->top) {
        unsigned id = owner_id(owner);
        uintptr_t top = FIL_STACK_TOP(FIL_CPUS + id);
        uintptr_t saved = fil_saved[id];
        /* Six callee-saved registers and the poll return PC are below
         * the live C stack. The upper 24 bytes belong to fil_smp_call. */
        require((saved & 15) == 8);
        high = top - 24;
        checked_range((void *)saved, 56, top - FIL_STRIDE + 4096, high);
        next = low = saved + 56;
    }
#endif
    for (frame *f = owner->top; f; f = f->parent) {
#ifdef FIL_SMP
        if (high) {
            checked_range(f, sizeof(*f), next, high);
            checked_range(f->site, sizeof(origin), 0x40010000, 0x40100000);
        }
#endif
        require(f->site && f->site->base);
        const node *n = f->site->base;
        for (unsigned depth = 0;; depth++) {
            require(depth < 64);
#ifdef FIL_SMP
            if (high)
                checked_range(n, sizeof(function_origin), 0x40010000, 0x40100000);
#endif
            if (n->count != UINT32_MAX)
                break;
            n = ((const inline_frame *)n)->parent.base;
        }
        const function_origin *fo = (const function_origin *)n;
        require(!fo->jumps && fo->auxes <= n->count && n->count < 256);
#ifdef FIL_SMP
        if (high) {
            size_t bytes = sizeof(*f) + sizeof(void *) * n->count;
            checked_range(f, bytes, next, high);
            next = (uintptr_t)f + bytes;
        }
#endif
        for (unsigned i = 0; i < n->count; i++) {
            if (!f->lower[i])
                continue;
            if (i < n->count - fo->auxes) {
                visited++;
                frame_roots += fugc_mark(stack, object(f->lower[i]));
            } else {
                stack_aux *aux = f->lower[i];
#ifdef FIL_SMP
                if (high)
                    checked_range(aux, sizeof(*aux), low, high);
#endif
                require(aux->count < 256);
#ifdef FIL_SMP
                if (high)
                    checked_range(aux, sizeof(*aux) + sizeof(void *) * aux->count, low, high);
#endif
                for (unsigned j = 0; j < aux->count; j++) {
                    visited += aux->lower[j] != NULL;
                    frame_roots += fugc_mark(stack, object(aux->lower[j]));
                }
            }
        }
    }
    return visited;
}

/* Globals are immortal, but their outgoing auxiliary pointers are roots.
 * Side metadata has exactly the lifetime of the slot containing it. */
__attribute__((noinline)) void collect(void)
{
    filc_mark_stack stack = {.count = 0};
    require(!filc_current_marking_state);
#ifdef FIL_SMP
    require(!__atomic_load_n(&active_owners, __ATOMIC_ACQUIRE));
#endif
    filc_current_marking_state = 1;
    for (unsigned i = 0; i < n_global; i++)
        filc_mark_stack_push(&stack, globals[i]);
    for (unsigned i = 0; i < n_alloc; i++)
        verse_heap_set_is_marked_relaxed(allocation_roots[i], true);
#ifdef FIL_SMP
    /* Only these two lanes can allocate after bootstrap. They are both
     * parked at compiler polls or both idle before the coordinator enters. */
    scan_frames(&stack, &early_thread);
    for (unsigned i = 0; i < FIL_WORKERS; i++) {
        thread *owner = &lanes[FIL_CPUS + i];
        /* Shared roots count as visits even if already marked by a peer. */
        unsigned visited = scan_frames(&stack, owner);
        if (owner->top)
            require(visited);
    }
#else
    scan_frames(&stack, &mutator);
#endif
    while (stack.count) {
        filc_object *o = stack.items[--stack.count];
        void **aux = aux_of(o);
        if (!aux)
            continue;
        require(size_of(o) <= ((flags(o) & GLOBAL) ? MAX_GLOBAL : 400));
        for (unsigned j = 0; j < (size_of(o) + 7) / 8; j++) {
            require(!((uintptr_t)aux[j] & 1)); /* no atomic boxes */
            if (fugc_mark(&stack, object(aux[j])) && !(flags(o) & GLOBAL))
                heap_edges++;
        }
    }
    live = 0;
    for (unsigned i = 0; i < SLOTS; i++) {
        struct slot *s = &heap[i];
        if (!s->allocated)
            continue;
        if (s->marked) {
            live++;
            s->marked = false;
        } else {
            s->header.aux = (uintptr_t)FREE << 48;
            s->header.upper = s->payload;
            s->allocated = false;
            reclaimed++;
        }
    }
    filc_current_marking_state = 0;
    cycles++;
}
void filc_pollcheck_slow(thread *t, const origin *site)
{
    require(t == &mutator && t->top && t->state == (ENTERED | REQUESTED));
    t->top->site = site;
    t->state = ENTERED;
#ifdef FIL_SMP
    if (t != &early_thread) {
        extern void fil_pause(unsigned);
        unsigned id = owner_id(t);
        struct owner_stats *b = &banks[id];
        require(b->reserved == 2 && !b->polls);
        b->polls++;
        unsigned prior = __atomic_fetch_and(&active_owners, ~(1u << id), __ATOMIC_ACQ_REL);
        require(prior & (1u << id));
        fil_pause(id);
        require(t == &mutator && t->state == ENTERED);
        return;
    }
#endif
    polls++;
    collect();
}
