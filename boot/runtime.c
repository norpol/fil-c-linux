// SPDX-License-Identifier: BSD-2-Clause
#include "abi.h"

#ifdef FIL_SMP
thread lanes[LANES] __attribute__((aligned(64))), early_thread;
#else
thread mutator __attribute__((aligned(64)));
#endif
struct handoff {
    uint64_t target, cr3, pid;
    char line[2048];
};
static const struct handoff *const boot = (void *)0x401ff000;
static bool armed, testing_bounds;
extern flight pizlonated_bootline(thread *, const origin *);
extern flight pizlonated_parse_boot(thread *, const origin *);
extern flight pizlonated_grow(thread *, const origin *);
extern flight pizlonated_drop(thread *, const origin *);
extern flight pizlonated_deliberate_bounds_error(thread *, const origin *);

void logstr(const char *s)
{
    while (*s)
        asm volatile("outb %0,$0xe9" ::"a"(*s++));
}
void number(uint64_t n)
{
    char buf[21], *p = buf + sizeof buf;
    *--p = 0;
    do {
        *--p = '0' + n % 10;
        n /= 10;
    } while (n);
    logstr(p);
}
static void hex(uint64_t n)
{
    char buf[17] = {0};
    for (int i = 15; i >= 0; i--, n >>= 4)
        buf[i] = "0123456789abcdef"[n & 15];
    logstr("0x");
    logstr(buf);
}
_Noreturn static void stop(unsigned status)
{
    asm volatile("outl %0,$0xf4" ::"a"(status));
    for (;;)
        asm volatile("cli; hlt");
}
_Noreturn void panic(const char *s)
{
    logstr("FAIL ");
    logstr(s);
    logstr("\n");
    stop(31);
}
void unexpected(void)
{
    panic("exception");
}
void overflow(void)
{
    panic("stack limit");
}
void filc_cc_args_check_failure(size_t got, size_t want, const origin *o)
{
    panic("argument size");
}
void filc_cc_rets_check_failure(size_t got, size_t want, const origin *o)
{
    panic("return size");
}
void filc_check_function_call_fail(flight f)
{
    panic("invalid function capability");
}
struct check {
    unsigned size;
    unsigned char align, offset, write;
    const origin *site;
};
void filc_optimized_access_check_fail(flight p, const struct check *check)
{
    logstr("Fil-C access rejected at ");
    logstr(check->site->base->function);
    logstr(" size=");
    number(check->size);
    logstr(" offset=");
    number((uintptr_t)p.ptr - (uintptr_t)p.lower);
    logstr("\n");
    if (testing_bounds && p.lower && size_of(object(p.lower)) == 32 &&
        (uintptr_t)p.ptr - (uintptr_t)p.lower == 32 && check->size == 1 && !check->write) {
        logstr("PASS bounds\n");
        stop(17);
    }
    panic("access");
}

extern void fault14(void), fault_other(void);
struct gate {
    uint16_t lo, cs, flags, mid;
    uint32_t hi, zero;
} __attribute__((packed));
static struct gate idt[256] __attribute__((aligned(16)));
static void install_idt(void)
{
    for (unsigned i = 0; i < 256; i++) {
        uintptr_t pc = (uintptr_t)(i == 14 ? fault14 : fault_other);
        idt[i] = (struct gate){pc, 16, 0x8e00, pc >> 16, pc >> 32, 0};
    }
    struct {
        uint16_t limit;
        void *base;
    } __attribute__((packed)) idtr = {sizeof idt - 1, idt};
    asm volatile("lidt %0" ::"m"(idtr) : "memory");
}

void page_fault(uint64_t addr, uint64_t err, uint64_t rip)
{
    logstr("#PF address=");
    hex(addr);
    logstr(" rip=");
    hex(rip);
    logstr(" error=");
    hex(err);
    logstr("\n");
    /* P=1, W=0, U=0, RSVD=0, I/D=1: supervisor execute on present NX page. */
    if (armed && addr == boot->target && rip == addr && err == 0x11) {
        logstr("PASS NX start_kernel\n");
        stop(16);
    }
    panic("unexpected page fault");
}

/* The generic entry thunk receives the function lower and an argument byte count.
 * It writes the normalized integer result into the thread's inline call buffer. */
static unsigned invoke(getter get)
{
    flight f = get(&mutator, NULL);
    require(f.lower && f.lower == f.ptr && (flags(object(f.lower)) & SPECIAL) == 128);
    function *fn = f.ptr;
    require(fn->signature == 2 && !mutator.top);
    result rc = fn->entry(&mutator, f.lower, 0);
    require(!rc.exception && rc.bytes == 8 && !mutator.top && !mutator.cc_aux[0]);
    return mutator.cc[0];
}

void boot_main(void)
{
    uint16_t cs;
    uint64_t cr3, rflags;
    install_idt();
    asm volatile("mov %%cs,%0; mov %%cr3,%1; pushfq; pop %2" : "=r"(cs), "=r"(cr3), "=r"(rflags));
    require(!(cs & 3) && !(rflags & 512) && cr3 == boot->cr3);
    logstr("CPL=");
    number(cs & 3);
    logstr(" CR3=");
    hex(cr3);
    logstr(" pid=");
    number(boot->pid);
    logstr("\n");
    mutator.state = ENTERED;
    mutator.tid = boot->pid;
    mutator.stack_limit = (void *)0x401e0000;
    flight line = pizlonated_bootline(&mutator, NULL);
    require(line.ptr == line.lower && line.lower &&
            size_of(object(line.lower)) == sizeof boot->line);
    for (size_t i = 0; i < sizeof boot->line; i++)
        ((char *)line.ptr)[i] = boot->line[i];
    unsigned mode = invoke(pizlonated_parse_boot);
    require(mode == 1 || mode == 2);
    logstr("PASS Linux cmdline_find_option last=filc\n");
    if (mode == 2) {
        testing_bounds = true;
        invoke(pizlonated_deliberate_bounds_error);
        panic("bounds check missing");
    }
    hold_uninitialized();
    for (unsigned round = 0; round < 4; round++) {
        require(invoke(pizlonated_grow) == 1);
        require(polls == round + 1 && live == (round == 0 ? 3 : 2) && frame_roots >= round + 1);
        if (!round)
            abandon_uninitialized();
        collect(); /* no active frame, only a global points into the cycle */
        require(live == 2 && heap_edges >= round + 1 && reclaimed == 2 * round + 1);
        require(invoke(pizlonated_drop) == 1);
        collect();
        require(!live && reclaimed == 2 * (round + 1) + 1 && reused == 2 * round);
    }
    logstr("PASS raw allocation root, indirect call and cyclic graph\nFUGC cycles=");
    number(cycles);
    logstr(" polls=");
    number(polls);
    logstr(" frame_marks=");
    number(frame_roots);
    logstr(" heap_edges=");
    number(heap_edges);
    logstr(" reclaimed=");
    number(reclaimed);
    logstr(" reused=");
    number(reused);
    logstr(" live=");
    number(live);
    logstr("\n");
    if (boot->pid) {
        logstr("PASS kthread collector\n");
        stop(18);
    }
    logstr("unported target=");
    hex(boot->target);
    logstr("\n");
    armed = true;
    asm volatile("jmp *%0" ::"r"(boot->target) : "memory");
    __builtin_unreachable();
}

#ifdef FIL_IO
#include "service.inc"
#endif

#ifdef FIL_SMP
#include "runtime.inc"
#endif
