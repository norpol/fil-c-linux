// SPDX-License-Identifier: GPL-2.0-only
/* Compiled with Fil-C. This code only sees the immutable input snapshot copied
 * into the checked global. No skb, buffer_head or other kernel pointer crosses. */
#include "contract.h"
#include "ether-check.h"

#ifdef FIL_SMP
#include "ops.h"
struct fil_request requests[FIL_CPUS];
#define checked requests[cpu]
#define FIL_ARGUMENT unsigned cpu
#else
struct fil_request checked;
#define FIL_ARGUMENT void
#endif
static unsigned le32(const unsigned char *p)
{
    return p[0] | p[1] << 8 | p[2] << 16 | (unsigned)p[3] << 24;
}
static unsigned be16(const unsigned char *p)
{
    return (unsigned)p[0] << 8 | p[1];
}

/* Port of block-size selection in Linux 6.12 ext4_load_super. The native
 * caller retains its existing ext4 validation as a second check. */
int fil_ext4_size(FIL_ARGUMENT)
{
    const unsigned char *s = checked.data;
    if (checked.op != FIL_SUPER || checked.length != 1024 || s[56] != 0x53 || s[57] != 0xef)
        return 0;
    unsigned log_block = le32(s + 24), log_cluster = le32(s + 28);
    if (log_block > 6 || log_cluster > 20)
        return 0;
    /* An explicit, test-only policy. Refuse an otherwise valid second disk. */
    const unsigned char *label = s + 120;
    if (label[0] == 'F' && label[1] == 'I' && label[2] == 'L' && label[3] == '_' &&
        label[4] == 'D' && label[5] == 'E' && label[6] == 'N' && label[7] == 'Y')
        return 0;
    return 1024U << log_block;
}

/* Return the permitted EtherType, or zero to drop. The isolated lab uses
 * plain Ethernet, ARP and unfragmented IPv4 UDP with a conventional header. */
int fil_receive(FIL_ARGUMENT)
{
    const unsigned char *s = checked.data;
    unsigned n = checked.length;
    if (checked.op != FIL_FRAME || n < 14 || n > FIL_BYTES)
        return 0;
    unsigned type = be16(s + 12);
    if (!eth_proto_is_802_3(htons(type)))
        return 0;
    if (type == 0x0806)
        return n >= 42 ? type : 0;
    if (type != 0x0800 || n < 42 || s[14] != 0x45 || s[23] != 17 || (be16(s + 20) & 0x3fff))
        return 0;
    unsigned total = be16(s + 16), udp = be16(s + 38);
    if (total < 28 || total > n - 14 || udp != total - 20)
        return 0;
    /* Demonstrate an observable decision in virtio-net before GRO. */
    if (be16(s + 36) == 39001 && udp >= 12 && s[42] == 'D' && s[43] == 'R' && s[44] == 'O' &&
        s[45] == 'P')
        return 0;
    return type;
}
