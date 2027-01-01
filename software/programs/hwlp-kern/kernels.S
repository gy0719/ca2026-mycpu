// SPDX-License-Identifier: MIT
// The kernels with hardware loops: one cv.setupi per entry, and no instruction
// that counts or branches. Loops that count with t4 in the plain form stay in
// software here too.

#include <hwlp.h>

    .macro  loop0 kernel, count
    cv_setupi 0, \count, end_\kernel\()_0
body_\kernel\()_0:
    inner_\kernel
end_\kernel\()_0:
    .endm

    .macro  loop1_begin kernel, count
    cv_setupi 1, \count, end_\kernel\()_1
body_\kernel\()_1:
    .endm

    .macro  loop1_end kernel
end_\kernel\()_1:
    .endm

#include "kernels.inc"
