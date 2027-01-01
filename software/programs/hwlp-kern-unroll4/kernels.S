// SPDX-License-Identifier: MIT
// The kernels with every innermost loop unrolled 4 times, what software can do
// without hardware loops. Loop 1 is that of the plain form.
//
// The count / 4 passes of the unrolled loop are followed by count % 4 passes of
// a remainder loop (body_<kernel>_r to end_<kernel>_r). Every count of this
// suite is a multiple of 4, so the remainder loop is skipped, but the test that
// skips it is executed, as for a count that is not known in advance. t3 counts
// the remainder; it is set before the unrolled loop, not right before its test,
// which would stall on it.

    .macro  loop0 kernel, count
    .if     (\count) < 4
    .error  "the unrolled loop needs at least 4 iterations"
    .endif
    li      t6, (\count) / 4
    li      t3, (\count) % 4
body_\kernel\()_0:
    .rept   4
    inner_\kernel
    .endr
end_\kernel\()_0:
    addi    t6, t6, -1
    bnez    t6, body_\kernel\()_0
    beqz    t3, 1f
body_\kernel\()_r:
    inner_\kernel
end_\kernel\()_r:
    addi    t3, t3, -1
    bnez    t3, body_\kernel\()_r
1:
    .endm

    .macro  loop1_begin kernel, count
    li      t5, \count
body_\kernel\()_1:
    .endm

    .macro  loop1_end kernel
end_\kernel\()_1:
    addi    t5, t5, -1
    bnez    t5, body_\kernel\()_1
    .endm

#include "kernels.inc"
