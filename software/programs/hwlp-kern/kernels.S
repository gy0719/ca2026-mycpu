// SPDX-License-Identifier: MIT
// The kernels with hardware loops: one cv.setup per entry, and no instruction
// that counts or branches. The count comes from the same li as in the plain
// form, so a loop differs from it by the addi and the bnez that are gone and the
// cv.setup that is new. Loops that count with t4 in the plain form stay in
// software here too.

#include <hwlp.h>

    .macro  loop0 kernel, count
    li      t6, \count
    cv_setup 0, t6, end_\kernel\()_0
body_\kernel\()_0:
    inner_\kernel
end_\kernel\()_0:
    .endm

    .macro  loop1_begin kernel, count
    li      t5, \count
    cv_setup 1, t5, end_\kernel\()_1
body_\kernel\()_1:
    .endm

    .macro  loop1_end kernel
end_\kernel\()_1:
    .endm

#include "kernels.inc"
