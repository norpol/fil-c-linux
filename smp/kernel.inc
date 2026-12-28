/* SPDX-License-Identifier: GPL-2.0-only */
#include <linux/fil_io.h>
#include <linux/completion.h>
#include <linux/cpuhplock.h>
#include <linux/interrupt.h>
#include <linux/proc_fs.h>
#include <linux/seq_file.h>
#include <linux/seqlock.h>
#include <linux/smp.h>
#include <asm/special_insns.h>
#include <asm/cmdline.h>
#include <asm/pgtable.h>
#include "fil_ops.h"

#if NR_CPUS != FIL_CPUS || defined(CONFIG_X86_5LEVEL) || defined(CONFIG_RANDOMIZE_BASE)
#error "Use the fixed four-vCPU Fil-C laboratory profile"
#endif

extern unsigned fil_borrow(unsigned long);
extern unsigned fil_smp_call(unsigned long, unsigned, unsigned, unsigned long);
bool fil_io_active;
static bool selected;
static bool parallel_mode __ro_after_init;
static unsigned long service_cr3;
static DEFINE_PER_CPU(bool, fil_busy);
static atomic_t mounts, packets, drops, softirqs, beats, blocked, idle_flush;
static unsigned long seen_cpus;
static DECLARE_COMPLETION(first_round);

/* Only the coordinator publishes this record, after all grants and the IPI
 * have returned. No direct IRQ writer or sleep inside a seqlock section. */
struct fil_progress {
    unsigned rounds, beats, blocked, idle, overlap, reclaimed, concurrent;
    int owners[FIL_WORKERS], collector;
};
static DEFINE_SEQLOCK(progress_lock);
static struct fil_progress published;

static void __init fil_start_service(void)
{
    struct handoff *h = (void *)(fil_blob + 0x1ff000);
    struct fil_request *req = (void *)(h + 1);

    BUILD_BUG_ON(sizeof(*h) + sizeof(*req) > PAGE_SIZE);
    prepare(0);
    service_cr3 = h->cr3;
    req->op = FIL_START;
    if (fil_borrow(service_cr3) != 1)
        panic("Fil-C bootstrap failed");
    mark("returned from Fil-C before start_kernel\n");
    selected = true;
}

/* Linux's NMI handler may see the private CR3. It must never enter the
 * payload. Maskable IRQs stay off through the switch, the bounded call
 * and the restoration of the host stack. No locks, waiting or printing. */
static bool claim_lane(void)
{
    if (in_nmi() || this_cpu_read(fil_busy))
        return false;
    this_cpu_write(fil_busy, true);
    return true;
}

static noinline unsigned enter_service(unsigned op, const void *input, unsigned length,
                                       bool test_nesting)
{
    unsigned long flags, host_cr3;
    unsigned cpu, lane, answer = 0;
    struct fil_request *mail;

    if (unlikely(in_nmi() || length > FIL_BYTES || (length && !input)))
        return 0;
    local_irq_save(flags);
    if (!claim_lane()) {
        if (op == FIL_IPI && !test_nesting)
            atomic_inc(&blocked);
        goto out;
    }
    host_cr3 = __read_cr3();
    cpu = raw_smp_processor_id();
    lane = cpu;
    if (op >= FIL_ALLOCATE) {
        if (unlikely(in_interrupt() || !(current->flags & PF_KTHREAD)))
            goto release;
        /* Separate stacks preserve suspended polls across Linux schedules. */
        lane = FIL_CPUS + cpu;
        if ((op <= FIL_TAKE && cpu >= FIL_WORKERS) ||
            (op >= FIL_SCAN && cpu != FIL_WORKERS))
            goto release;
    } else if (op == FIL_IPI) {
        /* One bounded nested entry must fail before touching the stack.
         * If the guard breaks the inner entry cannot recurse again. */
        if (!in_hardirq())
            goto release;
        if (test_nesting &&
            (enter_service(FIL_IPI, NULL, 0, false) || !this_cpu_read(fil_busy) ||
             !irqs_disabled() || raw_smp_processor_id() != cpu || __read_cr3() != host_cr3))
            goto release;
    } else {
        mail = (void *)(fil_blob + FIL_MAILBOX + PAGE_SIZE * cpu);
        mail->op = op;
        mail->length = length;
        memcpy(mail->data, input, length);
    }
    answer = fil_smp_call(service_cr3, cpu, op, FIL_STACK_TOP(lane));
    if (unlikely(!irqs_disabled() || raw_smp_processor_id() != cpu || __read_cr3() != host_cr3))
        panic("Fil-C bridge returned with wrong CPU state");
    set_bit(cpu, &seen_cpus);
release:
    this_cpu_write(fil_busy, false);
out:
    local_irq_restore(flags);
    return answer;
}

unsigned fil_io_call(unsigned op, const void *input, unsigned length)
{
    unsigned result;

    if (!smp_load_acquire(&fil_io_active) || in_nmi() ||
        (op != FIL_SUPER && op != FIL_FRAME))
        return 0;
    result = enter_service(op, input, length, false);
    if (op == FIL_SUPER) {
        atomic_inc(&mounts);
    } else {
        atomic_inc(&packets);
        if (!result)
            atomic_inc(&drops);
        if (in_serving_softirq())
            atomic_inc(&softirqs);
    }
    return result;
}

struct fil_owner {
    struct completion grant, done;
    unsigned op, result;
    u64 issued, finished;
    int pid;
};
static struct fil_owner owners[FIL_WORKERS];

/* Each completion publishes one command or reply. One grant per owner
 * can be outstanding. The coordinator joins all owners before scanning. */
static int fil_owner_loop(void *arg)
{
    struct fil_owner *owner = arg;
    u64 epoch = 0;

    owner->pid = current->pid;
    for (;;) {
        wait_for_completion(&owner->grant);
        if (unlikely(raw_smp_processor_id() != owner - owners || irqs_disabled()))
            panic("Fil-C owner migrated or IRQs disabled");
        if (unlikely(owner->issued != ++epoch))
            panic("Fil-C stale worker grant");
        owner->result = enter_service(owner->op, NULL, 0, false);
        owner->finished = epoch;
        complete(&owner->done);
    }
    return 0;
}

static void fil_issue(unsigned id, u64 epoch, unsigned op)
{
    struct fil_owner *owner = &owners[id];

    if (unlikely(owner->issued != owner->finished))
        panic("Fil-C worker %u still executing", id);
    owner->issued = epoch;
    owner->op = op;
    complete(&owner->grant);
}

static void fil_join(unsigned id, u64 epoch, unsigned op, unsigned expected)
{
    struct fil_owner *owner = &owners[id];

    if (unlikely(irqs_disabled() || in_interrupt()))
        panic("Fil-C attempted atomic wait");
    if (!wait_for_completion_timeout(&owner->done, 10 * HZ))
        panic("Fil-C worker %u op %u timeout", id, op);
    if (owner->finished != epoch || owner->result != expected)
        panic("Fil-C worker %u op %u stale result %u", id, op, owner->result);
}

static void fil_phase(u64 epoch, unsigned op, unsigned expected)
{
    unsigned i;
    bool together = parallel_mode && op == FIL_ALLOCATE;

    /* Only the initial private allocations can overlap. Global publication
     * and consumption remain ordered. There is no busy wait in the bridge. */
    for (i = 0; i < FIL_WORKERS; i++) {
        fil_issue(i, epoch, op);
        if (!together)
            fil_join(i, epoch, op, expected);
    }
    if (together)
        for (i = 0; i < FIL_WORKERS; i++)
            fil_join(i, epoch, op, expected);
}

static void fil_ipi(void *arg)
{
    unsigned cpu = raw_smp_processor_id();

    /* The scheduler can flush a pending call in the idle loop instead
     * of raising an IPI. Never count that as a hard-IRQ entry. */
    if (!in_hardirq()) {
        atomic_inc(&idle_flush);
        return;
    }
    if (enter_service(FIL_IPI, NULL, 0, true) != cpu + 100 || !irqs_disabled())
        panic("Fil-C IPI state");
    atomic_inc(&beats);
}

static void fil_collect_phase(struct fil_progress *p, unsigned op)
{
    unsigned result = enter_service(op, NULL, 0, false);

    if (op == FIL_SWEEP) {
        if ((result & ~FIL_SWEEP_CONCURRENT) != 4)
            panic("Fil-C reclamation mismatch");
        if (result & FIL_SWEEP_CONCURRENT) {
            if (!parallel_mode)
                panic("Fil-C unexpected serial overlap");
            p->concurrent++;
        }
        p->reclaimed += 4;
    } else if (result != 4) {
        panic("Fil-C collection failed op %u", op);
    }
}

static int fil_coordinator(void *unused)
{
    struct fil_progress next = { .collector = current->pid };
    unsigned i;
    int prev_mounts = 0, prev_rx = 0;
    u64 epoch = 0;

    for (;;) {
        int now_mounts, now_rx;

        if (unlikely(raw_smp_processor_id() != FIL_WORKERS || irqs_disabled()))
            panic("Fil-C coordinator migrated or IRQs disabled");
        fil_phase(++epoch, FIL_ALLOCATE, FIL_PARKED);
        fil_collect_phase(&next, FIL_SCAN);
        /* Enter hard IRQ on the CPU whose parked stack is still live. */
        if (smp_call_function_single(next.rounds % FIL_WORKERS, fil_ipi, NULL, 1))
            panic("Fil-C IPI not delivered");
        fil_phase(++epoch, FIL_RESUME, 1);
        fil_collect_phase(&next, FIL_PUBLISHED);
        fil_phase(++epoch, FIL_TAKE, 1);
        fil_collect_phase(&next, FIL_SWEEP);
        now_mounts = atomic_read(&mounts);
        now_rx = atomic_read(&packets);
        if (now_mounts != prev_mounts && now_rx != prev_rx)
            next.overlap++;
        prev_mounts = now_mounts;
        prev_rx = now_rx;
        next.rounds++;
        for (i = 0; i < FIL_WORKERS; i++)
            next.owners[i] = owners[i].pid;
        next.beats = atomic_read(&beats);
        next.blocked = atomic_read(&blocked);
        next.idle = atomic_read(&idle_flush);
        if (next.blocked != next.beats || next.beats + next.idle != next.rounds)
            panic("Fil-C IPI accounting mismatch");
        write_seqlock(&progress_lock);
        published = next;
        write_sequnlock(&progress_lock);
        if (next.rounds == 1) {
            pr_info("Fil-C SMP owners=%d,%d collector=%d cross-thread roots OK\n",
                    next.owners[0], next.owners[1], next.collector);
            complete(&first_round);
        }
        usleep_range(5000, 6000);
    }
    return 0;
}

static int fil_stats(struct seq_file *m, void *unused)
{
    struct fil_progress p;
    unsigned seq;

    do {
        seq = read_seqbegin(&progress_lock);
        p = published;
    } while (read_seqretry(&progress_lock, seq));
    /* I/O keeps advancing between rounds. Read its counters directly. */
    seq_printf(m, "online=%u cpumask=%lx worker0=%d worker1=%d collector=%d rounds=%u "
               "ipi=%u blocked=%u mounts=%d rx=%d drops=%d softirq=%d "
               "overlap=%u idle=%u reclaimed=%u parallel=%u concurrent=%u\n",
               num_online_cpus(), READ_ONCE(seen_cpus), p.owners[0], p.owners[1],
               p.collector, p.rounds, p.beats, p.blocked, atomic_read(&mounts),
               atomic_read(&packets), atomic_read(&drops), atomic_read(&softirqs),
               p.overlap, p.idle, p.reclaimed, (unsigned)parallel_mode, p.concurrent);
    return 0;
}

static void __init fil_launch(int (*entry)(void *), void *arg, unsigned cpu)
{
    struct task_struct *task = kthread_create(entry, arg, "fil-gc/%u", cpu);

    if (IS_ERR(task))
        panic("Fil-C cannot create kthread");
    kthread_bind(task, cpu);
    wake_up_process(task);
}

static int __init fil_online(void)
{
    unsigned i;

    if (!selected)
        return 0;
    /* x86 SMP unconditionally enables HOTPLUG_CPU. Parked private frames
     * belong to fixed CPUs for the lifetime of this opt-in guest. */
    parallel_mode = cmdline_find_option_bool(boot_command_line, "fil.parallel") > 0;
    cpu_hotplug_disable();
    if (num_online_cpus() != FIL_CPUS)
        panic("Fil-C lab needs four CPUs, got %u", num_online_cpus());
    /* Linux has now built its final kernel mappings. Preserve the native
     * upper half (including per-CPU resources and interrupt paths), replace
     * only the user half with our supervisor-only payload mappings. */
    memcpy(&tables[0][256], &init_top_pgt[256], 256 * sizeof(pgd_t));
    for (i = 0; i < FIL_CPUS; i++)
        tables[3][FIL_MAILBOX / PAGE_SIZE + i] &= ~2ULL;
    for (i = 0; i <= FIL_CPUS + FIL_WORKERS; i++)
        tables[3][(FIL_STACKS - 0x40000000 + i * FIL_STRIDE) / PAGE_SIZE] = 0;
    for (i = 0; i < FIL_WORKERS; i++) {
        init_completion(&owners[i].grant);
        init_completion(&owners[i].done);
        fil_launch(fil_owner_loop, &owners[i], i);
    }
    fil_launch(fil_coordinator, NULL, FIL_WORKERS);
    if (!wait_for_completion_timeout(&first_round, 30 * HZ))
        panic("Fil-C first round timeout");
    smp_store_release(&fil_io_active, true);
    if (!proc_create_single("fil_smp", 0444, NULL, fil_stats))
        panic("Fil-C proc entry");
    return 0;
}
late_initcall(fil_online);
