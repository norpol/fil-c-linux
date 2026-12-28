// SPDX-License-Identifier: BSD-2-Clause
/* Compiler-facing subset of Fil-C's filc_runtime.h. See PAS-LICENSE.txt. */
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
typedef struct {
    void *ptr, *lower;
} flight;
typedef struct {
    void *upper;
    uintptr_t aux;
} filc_object;
typedef struct {
    const char *function, *file;
    unsigned count;
} node;
typedef struct {
    const node *base;
    unsigned line, column;
} origin;
typedef struct {
    node base;
    void *personality;
    uint8_t throws, catches, jumps;
    unsigned auxes;
} function_origin;
typedef struct {
    node base;
    origin parent;
} inline_frame;
typedef struct frame {
    struct frame *parent;
    const origin *site;
    void *lower[];
} frame;
typedef struct {
    size_t count;
    void *lower[];
} stack_aux;
typedef struct {
    void *stack_limit;
    unsigned char state;
    unsigned tid;
    frame *top;
    unsigned char reserved[104];
    uintptr_t cc[32], cc_aux[32];
    unsigned char pad[2432];
    unsigned char allocators[27][208];
} thread;
typedef struct {
    bool exception;
    size_t bytes;
} result;
typedef result (*generic)(thread *, void *, size_t);
typedef struct {
    void *fast;
    generic entry;
    uint64_t signature;
} function;
typedef flight (*getter)(thread *, const origin *);
_Static_assert(offsetof(thread, top) == 16 && offsetof(thread, cc) == 128 &&
                   offsetof(thread, cc_aux) == 384 && offsetof(thread, allocators) == 3072,
               "thread ABI");
_Static_assert(sizeof(filc_object) == 16 && sizeof(flight) == 16 && sizeof(function_origin) == 40,
               "ABI");
#define MASK 0xffffffffffffUL
#define ENTERED 1
#define REQUESTED 2
#define GLOBAL 1
#define READONLY 2
#define FREE 4
#define SPECIAL (15 << 7)
#define COUNT(x) (sizeof(x) / sizeof((x)[0]))
#define require(x)                                                                                 \
    do {                                                                                           \
        if (!(x))                                                                                  \
            panic(#x);                                                                             \
    } while (0)
static inline filc_object *object(void *lower)
{
    return lower ? (filc_object *)lower - 1 : NULL;
}
static inline size_t size_of(filc_object *o)
{
    return (uintptr_t)o->upper - (uintptr_t)(o + 1);
}
static inline unsigned flags(filc_object *o)
{
    return o->aux >> 48;
}
static inline void **aux_of(filc_object *o)
{
    return (void **)(o->aux & MASK);
}
#ifdef FIL_SMP
#include "ops.h"
#define LANES (FIL_CPUS + FIL_WORKERS + 1)
extern thread lanes[LANES], early_thread;
extern uintptr_t fil_saved[FIL_WORKERS];
void **filc_object_ensure_aux_ptr_outline(thread *, filc_object *);
unsigned finish_allocation_round(void);
static inline thread *on_stack(void)
{
    uintptr_t sp;
    __asm__ volatile ("mov %%rsp,%0" : "=r"(sp));
    unsigned long lane = (sp - FIL_STACKS) / FIL_STRIDE;
    return lane < LANES ? &lanes[lane] : &early_thread;
}
#define mutator (*on_stack())
#else
extern thread mutator;
#endif
void logstr(const char *);
void number(uint64_t);
_Noreturn void panic(const char *);
void collect(void);
void hold_uninitialized(void);
void abandon_uninitialized(void);
extern unsigned cycles, live, reclaimed, reused, polls, frame_roots, heap_edges;
