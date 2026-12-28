// SPDX-License-Identifier: GPL-2.0-only
/* Runs exclusively on the native side. x86-64, 4-level paging, one CPU. */
#include <linux/init.h>
#include <linux/kernel.h>
#include <linux/kthread.h>
#include <linux/delay.h>
#include <linux/start_kernel.h>
#include <linux/string.h>
#include <asm/page.h>
#include <asm/setup.h>
#include <asm/msr.h>

extern unsigned char fil_blob[];
extern void fil_switch(unsigned long new_cr3);
static u64 tables[8][512] __aligned(4096);
#define NX (1ULL << 63)
#define TABLE(n) (__pa_symbol(tables) + (n) * 4096ULL + 3)
#define IDX(x, s) (((x) >> (s)) & 511)
struct handoff {
	unsigned long target, cr3, pid;
	char line[COMMAND_LINE_SIZE];
};

static __always_inline void mark(const char *s)
{
	while (*s)
		asm volatile("outb %0,$0xe9" ::"a"(*s++));
}

static __init void prepare(unsigned long pid)
{
	unsigned long base = __pa_symbol(fil_blob);
	unsigned long trampoline = (unsigned long)fil_switch;
	unsigned long target = (unsigned long)start_kernel;
	struct handoff *h = (void *)(fil_blob + 0x1ff000);
	unsigned int i;
	u64 efer;

	BUILD_BUG_ON(COMMAND_LINE_SIZE != 2048);
	local_irq_disable();
	rdmsrl(MSR_EFER, efer);
	if (!(efer & EFER_NX) || (trampoline & 4095) ||
	    IDX(trampoline, 39) != 511 || IDX(target, 39) != 511 ||
	    IDX(trampoline, 30) != IDX(target, 30) ||
	    (trampoline >> 12) == (target >> 12)) {
		mark("bad paging prerequisites\n");
		for (;;)
			asm volatile("hlt");
	}
	h->target = target;
	h->cr3 = __pa_symbol(tables);
	h->pid = pid;
	memcpy(h->line, boot_command_line, sizeof(h->line));
	h->line[sizeof(h->line) - 1] = 0;

	/* Supervisor pages only. 1 GiB virtual base, 2 MiB size. */
	tables[0][0] = TABLE(1);
	tables[1][1] = TABLE(2);
	tables[2][0] = TABLE(3);
	for (i = 0; i < 512; i++) {
		if (i == 478)
			continue; /* stack guard */
		tables[3][i] = (base + i * 4096UL) | 1 | (i < 16 ? 0 : NX) |
			       ((i >= 32 && i < 511) ? 2 : 0);
	}
	/* High half contains just the assembly bridge and one read-only NX page. */
	tables[0][511] = TABLE(4);
	tables[4][IDX(trampoline, 30)] = TABLE(5);
	tables[5][IDX(trampoline, 21)] = TABLE(6);
	tables[6][IDX(trampoline, 12)] = __pa_symbol(fil_switch) | 1;
	i = IDX(target, 21) == IDX(trampoline, 21) ? 6 : 7;
	tables[5][IDX(target, 21)] = TABLE(i);
	tables[i][IDX(target, 12)] = (__pa_symbol(start_kernel) & PAGE_MASK) |
				     NX | 1;
}

#if defined(CONFIG_EXT4_FS) && defined(CONFIG_VIRTIO_NET)
#ifdef CONFIG_SMP
#include "fil_smp.inc"
#else
#include "fil_adapter.inc"
#endif
#endif

static __init __noreturn void transfer(unsigned long pid)
{
	prepare(pid);
	mark("handoff\n");
	fil_switch(__pa_symbol(tables));
	unreachable();
}

void __init fil_early(void);
void __init fil_early(void)
{
	mark("x86_64_start_reservations\n");
	if (strstr(boot_command_line, " fil.strict"))
		transfer(0);
#if defined(CONFIG_EXT4_FS) && defined(CONFIG_VIRTIO_NET)
	if (strstr(boot_command_line, " fil.io"))
		fil_start_service();
#endif
	mark("native start_kernel\n");
}

static int __init fil_worker(void *arg)
{
	if (!(current->flags & PF_KTHREAD) || current->pid <= 2)
		panic("wrong Fil-C context");
	msleep(10); /* prove the new task can block and be scheduled again */
	pr_info("FIL worker=%s pid=%d PF_KTHREAD=1 resumed\n", current->comm,
		current->pid);
	mark("kthread resumed\n");
	transfer(current->pid);
}

static int __init fil_late(void)
{
	struct task_struct *worker;
	if (!strstr(boot_command_line, " fil.thread"))
		return 0;
	worker = kthread_run(fil_worker, NULL, "fil-gc");
	if (IS_ERR(worker))
		panic("cannot start fil-gc");
	/* This boot is terminal. Do not free init memory or exec userspace. */
	for (;;)
		msleep(1000);
}
early_initcall(fil_late);
