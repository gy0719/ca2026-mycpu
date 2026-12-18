// SPDX-License-Identifier: MIT
// quiz-sine: write the routines of Problem D of the quiz here, in RV32I
// assembly. The contracts are in quiz-sine.h; the checks in main.c say what each
// routine must compute, and `make -C <task> quiz` prints what it costs.
//
// Rules: base RV32I only (no M, no CSR, no ecall: scripts/quiz-check.py reads this
// object file); a0 and a1 carry the arguments and the results; s0 to s11 and sp
// must come back as they were; a routine may call another one of this file.
// The harness gives no table: the coefficients A, B and C of quiz_sinq are yours
// to derive and to place (quiz-sine.h says how), and so is Q = 1024.
// Every routine below returns zeros, so every check fails until you replace it.

    .text

    .globl quiz_f32_to_bf16
    .type quiz_f32_to_bf16, @function
quiz_f32_to_bf16:               # a0 = the BF16 pattern of the binary32 pattern a0 (no NaN)
    // u + u[16] + 0x7FFF, with 0x7FFF added as 0x8000 - 1: a carry into the
    // kept half rounds up; a tie (low half 0x8000) carries only when u[16]
    // is 1, to even. The three terms are independent, so that the stall
    // pipeline waits less between them.
    srli    t0, a0, 16          # the lowest bit of the part kept, u[16]
    lui     t1, 8               # 0x8000
    addi    a0, a0, -1
    andi    t0, t0, 1
    add     a0, a0, t1
    add     a0, a0, t0
    srli    a0, a0, 16          # drop the low half
    ret
    .size quiz_f32_to_bf16, .-quiz_f32_to_bf16

    .globl quiz_fold
    .type quiz_fold, @function
quiz_fold:                      # a0 = r (0 to Q), a1 = 1 when the sine of the angle a0 is negative
    srli    a1, a0, 11          # neg = bit 11, the half turn
    andi    a1, a1, 1
    // p = angle mod 2Q is the low 11 bits. Read as a signed 11-bit number
    // (bit 10 its sign) it is p when p < Q, and p - 2Q when p >= Q: then
    // r = 2Q - p is its magnitude. So r = |the low 11 bits, signed|, and the
    // shift left by 21 puts bit 10 in bit 31 to take that magnitude.
    slli    t0, a0, 21          # the low 11 bits at the top
    srai    t1, t0, 31          # t1 = bit 10 ? -1 : 0
    xor     t0, t0, t1          # the magnitude: (s ^ m) - m
    sub     t0, t0, t1
    srli    a0, t0, 21          # back down, unsigned: -Q gives Q
    ret
    .size quiz_fold, .-quiz_fold

    .globl quiz_mulq15
    .type quiz_mulq15, @function
// One bit of a shift-and-add product: when bit `mask` of mplier is set, add
// mcand << shift to acc. t3 is the scratch register.
.macro MUL_BIT acc, mcand, mplier, mask, shift
    andi    t3, \mplier, \mask
    beqz    t3, 1f
    .if \shift == 0
    add     \acc, \acc, \mcand
    .else
    slli    t3, \mcand, \shift
    add     \acc, \acc, t3
    .endif
1:
.endm

// Bits 0 to 10 of mplier: the masks that andi can hold.
.macro MUL_LOW11 acc, mcand, mplier
    MUL_BIT \acc, \mcand, \mplier, 1, 0
    MUL_BIT \acc, \mcand, \mplier, 2, 1
    MUL_BIT \acc, \mcand, \mplier, 4, 2
    MUL_BIT \acc, \mcand, \mplier, 8, 3
    MUL_BIT \acc, \mcand, \mplier, 16, 4
    MUL_BIT \acc, \mcand, \mplier, 32, 5
    MUL_BIT \acc, \mcand, \mplier, 64, 6
    MUL_BIT \acc, \mcand, \mplier, 128, 7
    MUL_BIT \acc, \mcand, \mplier, 256, 8
    MUL_BIT \acc, \mcand, \mplier, 512, 9
    MUL_BIT \acc, \mcand, \mplier, 1024, 10
.endm

// Four bits 4g to 4g + 3 of a1, which holds them as its four lowest bits.
.macro MULQ_GROUP g
    MUL_BIT t0, a0, a1, 1, (4 * \g)
    MUL_BIT t0, a0, a1, 2, (4 * \g + 1)
    MUL_BIT t0, a0, a1, 4, (4 * \g + 2)
    MUL_BIT t0, a0, a1, 8, (4 * \g + 3)
.endm

quiz_mulq15:                    # a0 = (a0 * a1) >> 15, unsigned, the product below 2^32
    bgeu    a0, a1, 1f          # make a1 the smaller one, the multiplier: it
    mv      t0, a0              #   is below 2^16 since the product is below
    mv      a0, a1              #   2^32, and it has fewer bits to go through
    mv      a1, t0
1:
    andi    t1, a1, 1           # bit 0 without a branch:
    neg     t1, t1              #   t1 = 0 or 0xFFFFFFFF
    and     t0, t1, a0          #   t0 = bit 0 ? x : 0
    MUL_BIT t0, a0, a1, 2, 1
    MUL_BIT t0, a0, a1, 4, 2
    MUL_BIT t0, a0, a1, 8, 3
    .irp g, 1, 2, 3
    srli    a1, a1, 4           # the next four bits of the multiplier
    beqz    a1, .Lmulq15_done   # nothing left to add
    MULQ_GROUP \g
    .endr
.Lmulq15_done:
    srli    a0, t0, 15          # the Q15 product, floored
    ret
    .size quiz_mulq15, .-quiz_mulq15

    .globl quiz_sinq
    .type quiz_sinq, @function
quiz_sinq:                      # a0 = P(x / Q) in Q15, x = a0 from 0 to Q
    // A = 51421, and A - B + C = 2^15, A - 3B + 5C = 0 give B = 20922 and
    // C = 2269. u = x << 5, so the two products by u need only x (11 bits):
    //   u2 = (u * u) >> 15 = (x * x) >> 5,   p = (u * t) >> 15 = (x * t) >> 10.
    li      t0, 0
    MUL_LOW11 t0, a0, a0        # t0 = x * x (x <= 1024 has bits 0 to 10)
    srli    a1, t0, 5           # a1 = u2
    // C * u2 with C = 2269 = 2^11 + 2^8 - 2^5 - 2^2 + 1: shifts and adds
    slli    t0, a1, 11
    slli    t1, a1, 8
    add     t0, t0, t1
    slli    t1, a1, 5
    sub     t0, t0, t1
    slli    t1, a1, 2
    sub     t0, t0, t1
    add     t0, t0, a1
    srli    t0, t0, 15
    lui     t2, 5
    addi    t2, t2, 442         # B = 20922 = 0x5000 + 442
    sub     t2, t2, t0          # t = B - ((C * u2) >> 15)
    // u2 * t: u2 (0 to 32768) is the multiplier, 16 bits
    li      t0, 0
    MUL_LOW11 t0, t2, a1        # bits 0 to 10 of u2
    srli    a1, a1, 11          # bits 11 to 15 of u2
    MUL_BIT t0, t2, a1, 1, 11
    MUL_BIT t0, t2, a1, 2, 12
    MUL_BIT t0, t2, a1, 4, 13
    MUL_BIT t0, t2, a1, 8, 14
    MUL_BIT t0, t2, a1, 16, 15
    srli    t0, t0, 15
    lui     t2, 13
    addi    t2, t2, -1827       # A = 51421 = 0xD000 - 1827
    sub     t2, t2, t0          # t = A - ((u2 * t) >> 15)
    li      t0, 0
    MUL_LOW11 t0, t2, a0        # t0 = x * t
    srli    a0, t0, 10          # p = (u * t) >> 15
    ret
    .size quiz_sinq, .-quiz_sinq
