// SPDX-License-Identifier: GPL-2.0-only
/* Compiled only by Fil-C. Each worker publishes a cycle for its peer. */
#include "ops.h"
extern void *zgc_alloc(__SIZE_TYPE__);
struct link {
    struct link *peer;
    unsigned stamp;
};
static struct link *exchange[FIL_WORKERS];
static volatile unsigned ticks[FIL_WORKERS];

int fil_heartbeat(unsigned cpu)
{
    return 100 + cpu;
}

int fil_publish(unsigned id)
{
    struct link *a = zgc_alloc(sizeof *a);
    struct link *b = zgc_alloc(sizeof *b);
    a->peer = b;
    b->peer = a;
    a->stamp = 101 + id;
    b->stamp = 701 + id;
    /* The allocation requests a compiler poll. No global root exists yet. */
    for (unsigned i = 0; i < 50; i++)
        ticks[id]++;
    if (exchange[id] || a->peer->peer != a || b->stamp != 701 + id)
        return 0;
    exchange[id] = a;
    return 1;
}

int fil_consume(unsigned id)
{
    unsigned other = id ^ 1;
    struct link *a = exchange[other];
    int ok = a->stamp == 101 + other && a->peer->stamp == 701 + other && a->peer->peer == a;
    exchange[other] = 0;
    return ok;
}
