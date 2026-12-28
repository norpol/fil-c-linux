// SPDX-License-Identifier: GPL-2.0-only
/* Reference guest only. No shell, shared libraries or disk. */
#include <asm/unistd.h>
static long call(long nr, long a, long b, long c, long d, long e)
{
    register long r10 asm("r10") = d;
    register long r8 asm("r8") = e;
    asm volatile("syscall"
                 : "+a"(nr)
                 : "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8)
                 : "memory", "rcx", "r11");
    return nr;
}
static void write_all(const char *s, long n)
{
    while (n > 0) {
        long k = call(__NR_write, 1, (long)s, n, 0, 0);
        if (k <= 0)
            return;
        s += k;
        n -= k;
    }
}
#define say(s) write_all(s, sizeof(s) - 1)
static long open_file(const char *name, int flags)
{
    return call(__NR_openat, -100, (long)name, flags, 0, 0);
}
static void stop(void)
{
    call(__NR_reboot, 0xfee1dead, 0x28121969, 0x1234567, 0, 0);
    for (;;)
        call(__NR_pause, 0, 0, 0, 0, 0);
}
static void dump(const char *name)
{
    static char buf[4096];
    long fd = open_file(name, 0);
    if (fd < 0) {
        say("trace-open-error\n");
        stop();
    }
    long n;
    while ((n = call(__NR_read, fd, (long)buf, sizeof buf, 0, 0)) > 0)
        write_all(buf, n);
    if (n < 0) {
        say("trace-read-error\n");
        stop();
    }
}
__attribute__((force_align_arg_pointer)) void _start(void)
{
    say("REF pid1 userspace\n");
    if (call(__NR_mount, (long)"tracefs", (long)"/trace", (long)"tracefs", 0, 0)) {
        say("trace-mount-error\n");
        stop();
    }
    long fd = open_file("/test_module.ko", 0);
    if (fd < 0 || call(__NR_finit_module, fd, (long)"", 0, 0, 0)) {
        say("module-error\n");
        stop();
    }
    say("REF module initialized\n");
    long ctl = open_file("/trace/tracing_on", 1);
    if (ctl < 0 || call(__NR_write, ctl, (long)"0", 1, 0, 0) != 1) {
        say("trace-control-error\n");
        stop();
    }
    dump("/trace/per_cpu/cpu0/stats");
    say("TRACE BEGIN\n");
    dump("/trace/trace");
    say("TRACE END\n");
    stop();
}
