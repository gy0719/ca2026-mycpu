// SPDX-License-Identifier: MIT
// quiz-arith: write the routines of Problem C of the quiz here, in RV32I
// assembly. The contracts are in quiz-arith.h; the checks in main.c say what each
// routine must compute, and `make -C <task> quiz` prints what it costs.
//
// Rules: base RV32I only (no M, no CSR, no ecall: scripts/quiz-check.py reads this
// object file); a0 and a1 carry the arguments and the results; s0 to s11 and sp
// must come back as they were; a routine may call another one of this file.
// Every routine below returns zeros, so every check fails until you replace it.

    .text

    .globl quiz_mulu
    .type quiz_mulu, @function
// One bit of the multiplier: when bit `mask` of the current group of b is set,
// add a << shift to the product. a itself is never shifted: the shift amount is a
// constant of the unrolled code.
.macro MULU_BIT mask, shift
    andi    t1, a1, \mask
    beqz    t1, 1f
    slli    t1, a0, \shift
    add     t0, t0, t1
1:
.endm

// One group of four bits, the bits 4 * g to 4 * g + 3 of b, which a1 holds
// shifted down so that they are its four lowest bits.
.macro MULU_GROUP g
    MULU_BIT 1, (4 * \g)
    MULU_BIT 2, (4 * \g + 1)
    MULU_BIT 4, (4 * \g + 2)
    MULU_BIT 8, (4 * \g + 3)
.endm

quiz_mulu:                      # a0 = a * b modulo 2^32, a = a0, b = a1
    andi    t1, a1, 1           # bit 0 without a branch:
    neg     t1, t1              #   t1 = 0 or 0xFFFFFFFF
    and     t0, t1, a0          #   t0 = bit 0 ? a : 0
    MULU_BIT 2, 1
    MULU_BIT 4, 2
    MULU_BIT 8, 3
    .irp g, 1, 2, 3, 4, 5, 6, 7
    srli    a1, a1, 4           # the next four bits of b
    beqz    a1, .Lmulu_done     # nothing left to add
    MULU_GROUP \g
    .endr
.Lmulu_done:
    mv      a0, t0
    ret
    .size quiz_mulu, .-quiz_mulu

    .globl quiz_qmul15
    .type quiz_qmul15, @function
quiz_qmul15:                    # a0 = a * b in Q15, rounded, a tie away from zero
    li      a0, 0
    ret
    .size quiz_qmul15, .-quiz_qmul15

    .globl quiz_udivmod
    .type quiz_udivmod, @function
quiz_udivmod:                   # a0 = n / d, a1 = n % d (unsigned, d != 0)
    li      a0, 0
    li      a1, 0
    ret
    .size quiz_udivmod, .-quiz_udivmod

    .globl quiz_isqrt
    .type quiz_isqrt, @function
quiz_isqrt:                     # a0 = floor(sqrt(x)), a1 = x - a0 * a0
    li      a0, 0
    li      a1, 0
    ret
    .size quiz_isqrt, .-quiz_isqrt

    .globl quiz_smin
    .type quiz_smin, @function
quiz_smin:                      # a0 = the smaller of a0 and a1 (signed)
    li      a0, 0
    ret
    .size quiz_smin, .-quiz_smin

    .globl quiz_clz5
    .type quiz_clz5, @function
quiz_clz5:                      # a0 = the leading zeros of a0 (a0 != 0)
    li      a0, 0
    ret
    .size quiz_clz5, .-quiz_clz5
