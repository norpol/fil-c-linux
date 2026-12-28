/* SPDX-License-Identifier: GPL-2.0-only */
#pragma once
#define FIL_CPUS 4
#define FIL_WORKERS 2
#define FIL_IPI 4
#define FIL_ALLOCATE 5
#define FIL_RESUME 6
#define FIL_TAKE 7
#define FIL_SCAN 8
#define FIL_PUBLISHED 9
#define FIL_SWEEP 10
#define FIL_PARKED 2
/* FIL_SWEEP returns the number reclaimed plus this measured flag. */
#define FIL_SWEEP_CONCURRENT 0x100
#define FIL_MAILBOX 0x100000
#define FIL_STACKS 0x40140000
#define FIL_STRIDE 0x10000
#define FIL_STACK_TOP(lane) (FIL_STACKS + ((lane) + 1) * FIL_STRIDE)
