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
// The three products read tables of multiples on the stack, three bits of the
// multiplier at a time, as quiz_mulu of quiz-arith does: X[k] = k * x at sp and
// U[k] = k * u2 at sp + 32, k = 0 to 7. The byte offset of digit d of v (bits 3d
// to 3d + 2) is (v >> (3d - 2)) & 28, or (v << 2) & 28 for d = 0. Every step
// works on several digits side by side, with no branch, so that an instruction
// rarely needs the result of the one just before it.
quiz_sinq:                      # a0 = P(x / Q) in Q15, x = a0 from 0 to Q
    // A = 51421, and A - B + C = 2^15, A - 3B + 5C = 0 give B = 20922 and
    // C = 2269. u = x << 5, so the two products by u need only x (11 bits):
    //   u2 = (u * u) >> 15 = (x * x) >> 5,   p = (u * t) >> 15 = (x * t) >> 10.
    addi    sp, sp, -64
    slli    t1, a0, 1           # X: 2x
    slli    t3, a0, 2           # 4x
    slli    a2, a0, 2           # a2 to a5: offsets of the digits 0 to 3 of x
    srli    a3, a0, 1
    srli    a4, a0, 4
    add     t2, t1, a0          # 3x
    add     t4, t3, a0          # 5x
    srli    a5, a0, 7
    andi    a2, a2, 28
    add     t5, t3, t1          # 6x
    andi    a3, a3, 28
    add     t6, t3, t2          # 7x
    andi    a4, a4, 28
    sw      zero, 0(sp)
    andi    a5, a5, 28
    sw      a0, 4(sp)
    add     a2, a2, sp
    sw      t1, 8(sp)
    add     a3, a3, sp
    sw      t2, 12(sp)
    add     a4, a4, sp
    sw      t3, 16(sp)
    add     a5, a5, sp
    sw      t4, 20(sp)
    sw      t5, 24(sp)
    sw      t6, 28(sp)
    lw      a2, 0(a2)           # X[digit d of x]
    lw      a3, 0(a3)
    lw      a4, 0(a4)
    lw      a5, 0(a5)
    addi    a7, sp, 32          # a7 = &U[0]
    slli    a3, a3, 3
    slli    a4, a4, 6
    slli    a5, a5, 9
    add     a2, a2, a3
    lui     a6, 5
    add     a4, a4, a5
    addi    a6, a6, 442         # B = 20922 = 0x5000 + 442
    add     a2, a2, a4          # x * x
    lui     a0, 13              # x is in X[1] now: a0 can hold A
    srli    a1, a2, 5           # u2
    // U: the table of u2, and C * u2 from its entries, C = 2269 = 0o4335:
    // C * u2 = 5u2 + (3u2 << 3) + (3u2 << 6) + (4u2 << 9)
    addi    a0, a0, -1827       # A = 51421 = 0xD000 - 1827
    slli    t1, a1, 1           # 2u2
    slli    t3, a1, 2           # 4u2
    sw      zero, 32(sp)
    sw      a1, 36(sp)
    add     t2, t1, a1          # 3u2
    add     t4, t3, a1          # 5u2
    sw      t1, 40(sp)
    add     t5, t3, t1          # 6u2
    slli    a5, t3, 9
    add     t6, t3, t2          # 7u2
    slli    a3, t2, 3
    slli    a4, t2, 6
    sw      t2, 44(sp)
    add     a5, a5, t4
    sw      t3, 48(sp)
    add     a3, a3, a4
    sw      t4, 52(sp)
    sw      t5, 56(sp)
    add     a3, a3, a5          # C * u2
    sw      t6, 60(sp)
    srli    a3, a3, 15
    sub     a3, a6, a3          # t = B - ((C * u2) >> 15), 15 bits
    // u2 * t: digits 0 to 4 of t, table U
    slli    t1, a3, 2
    srli    t2, a3, 1
    srli    t3, a3, 4
    srli    t4, a3, 7
    srli    t5, a3, 10
    andi    t1, t1, 28
    andi    t2, t2, 28
    andi    t3, t3, 28
    andi    t4, t4, 28
    andi    t5, t5, 28
    add     t1, t1, a7
    add     t2, t2, a7
    add     t3, t3, a7
    add     t4, t4, a7
    add     t5, t5, a7
    lw      t1, 0(t1)
    lw      t2, 0(t2)
    lw      t3, 0(t3)
    lw      t4, 0(t4)
    lw      t5, 0(t5)
    slli    t2, t2, 3
    slli    t3, t3, 6
    slli    t4, t4, 9
    slli    t5, t5, 12
    add     t1, t1, t2
    add     t3, t3, t4
    add     t1, t1, t5
    add     t1, t1, t3          # u2 * t
    srli    t1, t1, 15
    sub     a3, a0, t1          # t = A - ((u2 * t) >> 15), 16 bits
    // x * t: digits 0 to 5 of t, table X
    slli    t1, a3, 2
    srli    t2, a3, 1
    srli    t3, a3, 4
    srli    t4, a3, 7
    srli    t5, a3, 10
    srli    t6, a3, 13
    andi    t1, t1, 28
    andi    t2, t2, 28
    andi    t3, t3, 28
    andi    t4, t4, 28
    andi    t5, t5, 28
    andi    t6, t6, 28
    add     t1, t1, sp
    add     t2, t2, sp
    add     t3, t3, sp
    add     t4, t4, sp
    add     t5, t5, sp
    add     t6, t6, sp
    lw      t1, 0(t1)
    lw      t2, 0(t2)
    lw      t3, 0(t3)
    lw      t4, 0(t4)
    lw      t5, 0(t5)
    lw      t6, 0(t6)
    slli    t2, t2, 3
    slli    t3, t3, 6
    slli    t4, t4, 9
    slli    t5, t5, 12
    slli    t6, t6, 15
    add     t1, t1, t2
    add     t3, t3, t4
    add     t5, t5, t6
    addi    sp, sp, 64
    add     t1, t1, t3
    add     t1, t1, t5          # x * t
    srli    a0, t1, 10          # p = (u * t) >> 15
    ret
    .size quiz_sinq, .-quiz_sinq
