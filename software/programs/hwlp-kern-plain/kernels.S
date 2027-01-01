// SPDX-License-Identifier: MIT
// The kernels with plain loops: every iteration counts a register down with
// addi and branches back with bnez.

    .macro  loop0 kernel, count
    li      t6, \count
body_\kernel\()_0:
    inner_\kernel
end_\kernel\()_0:
    addi    t6, t6, -1
    bnez    t6, body_\kernel\()_0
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
