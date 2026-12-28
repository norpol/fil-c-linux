/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef FIL_IO_CONTRACT_H
#define FIL_IO_CONTRACT_H
/* Plain values only. Always built for the same x86_64 ABI on both sides. */
#define FIL_START 1
#define FIL_SUPER 2
#define FIL_FRAME 3
#define FIL_BYTES 1024
struct fil_request {
    unsigned op;
    unsigned length;
    unsigned char data[FIL_BYTES];
};
#ifdef __KERNEL__
extern bool fil_io_active;
unsigned fil_io_call(unsigned op, const void *input, unsigned length);
#endif
#endif
