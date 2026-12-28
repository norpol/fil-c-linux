// SPDX-License-Identifier: GPL-2.0-only
/* Compiled only by Fil-C. No calls into classic C. */
extern int cmdline_find_option(const char *, const char *, char *, int);
extern int cmdline_find_option_bool(const char *, const char *);
extern void *zgc_alloc(__SIZE_TYPE__);
char bootline[2048];
static char value[32];

int parse_boot(void)
{
    if (cmdline_find_option(bootline, "fil.probe", value, sizeof value) != 4 || value[0] != 'f' ||
        value[1] != 'i' || value[2] != 'l' || value[3] != 'c' || value[4] != 0)
        return 0;
    return cmdline_find_option_bool(bootline, "fil.bad") > 0 ? 2 : 1;
}

struct node {
    struct node *next;
    unsigned long tag;
};
static struct node *root;
static volatile unsigned long ticks;
static unsigned long add(unsigned long a)
{
    return a + 1;
}
static unsigned long sub(unsigned long a)
{
    return a - 1;
}
static unsigned long (*volatile op)(unsigned long);

int grow(void)
{
    struct node *a = zgc_alloc(sizeof *a);
    struct node *b = zgc_alloc(sizeof *b);
    a->next = b;
    b->next = a;
    a->tag = 41;
    b->tag = 42;
    /* A real compiler poll on a loop backedge. The only roots are in
       the compiler's live frame until the loop finishes. */
    for (unsigned i = 0; i < 50; i++)
        ticks++;
    root = a;
    op = (ticks & 1) ? sub : add;
    return op(root->tag) == b->tag && b->next == root;
}

int drop(void)
{
    int ok = root->next->next == root && root->next->tag == 42;
    root = 0;
    op = 0;
    return ok;
}

static volatile unsigned bad_index = 32;
int deliberate_bounds_error(void)
{
    return value[bad_index];
}
