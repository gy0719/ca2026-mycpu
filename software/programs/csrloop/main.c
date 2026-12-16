// SPDX-License-Identifier: MIT
// T4 Q3: a loop that reads mhpmcounter3 with csrr in every iteration. A CSR
// instruction serializes the pipeline: it waits in ID until EX and MEM are
// empty, and no younger instruction leaves ID until it has committed.
//
// mhpmcounter3 counts event "other" (HPM_EVENT_OTHER), which holds the cycles
// of serialization, so the difference of two consecutive reads is the number of
// "other" cycles that one iteration costs. The sub right behind the csrr reads
// its result: it is the younger instruction of the question.
//
// Every other operand of the loop is read at distance 3 or more from the
// instruction that writes it, so that no data hazard of the hazard table adds
// to the serialization.
//
// Class privileged: the machine-mode counters, MyCPU with Zicsr only.

#include <mmio.h>
#include <stdint.h>
#include <stdio.h>

// Every program is built for every ARCH (also without Zicsr, where this one is
// never run): its CSR instructions are assembled with Zicsr enabled locally.
#define ZICSR_ON ".option push\n.option arch, +zicsr\n"
#define ZICSR_OFF "\n.option pop"

#define N 100

int main(void)
{
    uint32_t sum;
    // mhpmcounter3 counts "other", from 0
    __asm__ volatile(ZICSR_ON
                     "csrw mcountinhibit, zero\n"
                     "csrw mhpmevent3, %0\n"
                     "csrw mhpmcounter3, zero" ZICSR_OFF
                     :
                     : "r"(HPM_EVENT_OTHER));
    __asm__ volatile(ZICSR_ON
                     "    li    t3, %1\n"
                     "    li    t5, 0\n"
                     "    li    t6, 0\n"
                     "1:  addi  t3, t3, -1\n"
                     "    csrr  a1, mhpmcounter3\n"  // serializes
                     "    sub   t4, a1, t6\n"        // reads the csrr's result
                     "    mv    t6, a1\n"
                     "    nop\n"
                     "    add   t5, t5, t4\n"
                     "    bnez  t3, 1b\n"
                     "    mv    %0, t5" ZICSR_OFF
                     : "=r"(sum)
                     : "i"(N)
                     : "t3", "t4", "t5", "t6", "a1");
    // sum is the last read: it depends on the core, so it is not printed
    printf("csrloop: %d reads of mhpmcounter3, %s\n", N,
           sum ? "counted" : "zero");
    return 0;
}
