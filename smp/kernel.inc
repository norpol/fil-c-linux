/* SPDX-License-Identifier: GPL-2.0-only */
#include <linux/fil_io.h>
#include <linux/completion.h>
#include <linux/interrupt.h>
#include <linux/proc_fs.h>
#include <linux/seq_file.h>
#include <linux/smp.h>
#include <asm/pgtable.h>
#include "fil_ops.h"

#if NR_CPUS != FIL_CPUS || defined(CONFIG_X86_5LEVEL) || defined(CONFIG_RANDOMIZE_BASE)
#error "Use the fixed four-vCPU Fil-C laboratory profile"
#endif

extern unsigned fil_borrow(unsigned long);
extern unsigned fil_smp_call(unsigned long, unsigned, unsigned, unsigned long);
bool fil_io_active;
static bool selected;
static unsigned long service_cr3;
static DEFINE_PER_CPU(bool, fil_busy);
static atomic_t mounts, packets, drops, softirqs, beats, blocked, rounds, overlap, idle_flush;
static unsigned long seen_cpus;
static int collector_pid;
static unsigned last_sweep;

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

static unsigned enter_service(unsigned op, const void *input, unsigned length)
{
    unsigned long flags;
    unsigned cpu, lane, answer = 0;
    struct fil_request *mail;

    if (unlikely(in_nmi() || length > FIL_BYTES || (length && !input)))
        return 0;
    local_irq_save(flags);
    if (!claim_lane())
        goto out;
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
        /* Exercise the actual nesting check inside an IPI. */
        if (!in_hardirq() || claim_lane())
            goto release;
        atomic_inc(&blocked);
    } else {
        mail = (void *)(fil_blob + FIL_MAILBOX + PAGE_SIZE * cpu);
        mail->op = op;
        mail->length = length;
        memcpy(mail->data, input, length);
    }
    answer = fil_smp_call(service_cr3, cpu, op, FIL_STACK_TOP(lane));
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
    result = enter_service(op, input, length);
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
    int pid;
};
static struct fil_owner owners[FIL_WORKERS];

/* Completions transfer ownership of the heap, including the suspended
 * stack. At most one grant is outstanding. No rendezvous under IRQ-off. */
static int fil_owner_loop(void *arg)
{
    struct fil_owner *owner = arg;

    owner->pid = current->pid;
    for (;;) {
        wait_for_completion(&owner->grant);
        owner->result = enter_service(owner->op, NULL, 0);
        complete(&owner->done);
    }
    return 0;
}

static void fil_grant(unsigned id, unsigned op, unsigned expected)
{
    struct fil_owner *owner = &owners[id];

    owner->op = op;
    complete(&owner->grant);
    if (!wait_for_completion_timeout(&owner->done, 10 * HZ) || owner->result != expected)
        panic("Fil-C worker %u op %u result %u", id, op, owner->result);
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
    if (enter_service(FIL_IPI, NULL, 0) != cpu + 100 || !irqs_disabled())
        panic("Fil-C IPI state");
    atomic_inc(&beats);
}

static void fil_collect_phase(unsigned op)
{
    unsigned result = enter_service(op, NULL, 0);

    if (op == FIL_SWEEP) {
        if (result != last_sweep + 4)
            panic("Fil-C reclamation mismatch");
        WRITE_ONCE(last_sweep, result);
    } else if (result != 4) {
        panic("Fil-C collection failed op %u", op);
    }
}

static int fil_coordinator(void *unused)
{
    unsigned i;
    int prev_mounts = 0, prev_rx = 0;

    collector_pid = current->pid;
    for (;;) {
        int now_mounts, now_rx;

        for (i = 0; i < FIL_WORKERS; i++)
            fil_grant(i, FIL_ALLOCATE, FIL_PARKED);
        fil_collect_phase(FIL_SCAN);
        /* Enter hard IRQ on the CPU whose parked stack is still live. */
        if (smp_call_function_single(atomic_read(&rounds) % FIL_WORKERS, fil_ipi, NULL, 1))
            panic("Fil-C IPI not delivered");
        for (i = 0; i < FIL_WORKERS; i++)
            fil_grant(i, FIL_RESUME, 1);
        fil_collect_phase(FIL_PUBLISHED);
        for (i = 0; i < FIL_WORKERS; i++)
            fil_grant(i, FIL_TAKE, 1);
        fil_collect_phase(FIL_SWEEP);
        now_mounts = atomic_read(&mounts);
        now_rx = atomic_read(&packets);
        if (now_mounts != prev_mounts && now_rx != prev_rx)
            atomic_inc(&overlap);
        prev_mounts = now_mounts;
        prev_rx = now_rx;
        if (atomic_inc_return(&rounds) == 1)
            pr_info("Fil-C SMP owners=%d,%d collector=%d cross-thread roots OK\n",
                    owners[0].pid, owners[1].pid, collector_pid);
        usleep_range(5000, 6000);
    }
    return 0;
}

static int fil_stats(struct seq_file *m, void *unused)
{
    unsigned n = atomic_read(&rounds);

    seq_printf(m, "online=%u cpumask=%lx worker0=%d worker1=%d collector=%d rounds=%u "
               "ipi=%d blocked=%d mounts=%d rx=%d drops=%d softirq=%d overlap=%d idle=%d reclaimed=%u\n",
               num_online_cpus(), READ_ONCE(seen_cpus), owners[0].pid, owners[1].pid,
               collector_pid, n, atomic_read(&beats), atomic_read(&blocked),
               atomic_read(&mounts), atomic_read(&packets), atomic_read(&drops),
               atomic_read(&softirqs), atomic_read(&overlap), atomic_read(&idle_flush), READ_ONCE(last_sweep));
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
    smp_store_release(&fil_io_active, true);
    for (i = 0; i < FIL_WORKERS; i++) {
        init_completion(&owners[i].grant);
        init_completion(&owners[i].done);
        fil_launch(fil_owner_loop, &owners[i], i);
    }
    fil_launch(fil_coordinator, NULL, FIL_WORKERS);
    if (!proc_create_single("fil_smp", 0444, NULL, fil_stats))
        panic("Fil-C proc entry");
    return 0;
}
late_initcall(fil_online);
