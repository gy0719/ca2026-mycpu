// SPDX-License-Identifier: MIT
// T5 Q3: the cost of a store to a device register against a store to the RAM.
//
// Two loops of the same shape, 8 iterations of 8 stores each:
//   - the first stores '.' to SimCtrl's PUTC (0x10001004), which reaches the
//     device through the crossbar and a MemPortSlave shell;
//   - the second stores to 8 words of a buffer in the RAM.
// Each iteration is 8 sw, an addi and a bnez. The stores use registers set
// before the loop, and the addi -> bnez pair is the only dependence (ALU result
// at distance 1, forwarded), so the stores themselves set the difference.
//
// Class privileged: it stores to SimCtrl directly, which rv32emu does not have.

#include <mmio.h>
#include <stdint.h>
#include <stdio.h>

#define N 8  // iterations; each has 8 stores

static volatile uint32_t buf[8];

int main(void)
{
    uintptr_t putc_reg = SIMCTRL_BASE + SIMCTRL_PUTC;
    uintptr_t ram = (uintptr_t) buf;

    // 64 stores to PUTC: every store prints one '.' on the console
    __asm__ volatile(
        "    li    t3, %[n]\n"
        "    li    t0, 46\n"  // '.'
        "1:  sw    t0, 0(%[p])\n"
        "    sw    t0, 0(%[p])\n"
        "    sw    t0, 0(%[p])\n"
        "    sw    t0, 0(%[p])\n"
        "    sw    t0, 0(%[p])\n"
        "    sw    t0, 0(%[p])\n"
        "    sw    t0, 0(%[p])\n"
        "    sw    t0, 0(%[p])\n"
        "    addi  t3, t3, -1\n"
        "    bnez  t3, 1b\n"
        :
        : [p] "r"(putc_reg), [n] "i"(N)
        : "t0", "t3", "memory");

    // 64 stores to the RAM: the 8 words of buf, 8 times
    __asm__ volatile(
        "    li    t3, %[n]\n"
        "    li    t0, 46\n"
        "1:  sw    t0, 0(%[r])\n"
        "    sw    t0, 4(%[r])\n"
        "    sw    t0, 8(%[r])\n"
        "    sw    t0, 12(%[r])\n"
        "    sw    t0, 16(%[r])\n"
        "    sw    t0, 20(%[r])\n"
        "    sw    t0, 24(%[r])\n"
        "    sw    t0, 28(%[r])\n"
        "    addi  t3, t3, -1\n"
        "    bnez  t3, 1b\n"
        :
        : [r] "r"(ram), [n] "i"(N)
        : "t0", "t3", "memory");

    printf(
        "\nstoreloop: %d stores to PUTC, %d stores to the RAM, buf[7] = '%c'\n",
        8 * N, 8 * N, (char) buf[7]);
    return 0;
}
