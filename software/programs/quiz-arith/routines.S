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
// quiz_mulu reads b three bits at a time, digit d = bits 3d to 3d + 2, and adds
// table[digit d] << 3d, where table[k] = k * a sits on the stack. v_d = b >> (3d - 2)
// holds digit d at bits 2 to 4, so v_d & 28 is its byte offset in the table.
// The work of three digits overlaps, so no instruction waits for the one just
// before it: digit d is added, digit d + 1 is loaded, the offset of digit d + 2 is
// computed. Registers: a0 the product, t3 a term, t6 = 4; the others alternate
// between even and odd digits.
// Digit d: v_{d+1} in vcur, its table address in rcur, table[digit d] in ld.
.macro MULU_DIGIT d, vcur, vnext, ld, lnext, rcur, rnext
    srli    \vnext, \vcur, 3       # v_{d+2}
    slli    t3, \ld, (3 * \d)      # table[digit d] << 3d
    lw      \lnext, 0(\rcur)       # table[digit d + 1]
    andi    \rnext, \vnext, 28     # offset of digit d + 2
    add     a0, a0, t3
    bltu    \vcur, t6, .Lmulu_done # v_{d+1} < 4: no bit of b is left
    add     \rnext, \rnext, sp
.endm

quiz_mulu:                      # a0 = a * b modulo 2^32, a = a0, b = a1
    addi    sp, sp, -32         # table[0..7] = 0, a, ..., 7a
    slli    t1, a0, 1           # 2a
    slli    t3, a0, 2           # 4a
    andi    t0, a1, 7           # digit 0
    sw      zero, 0(sp)
    add     t2, t1, a0          # 3a
    add     t4, t3, a0          # 5a
    slli    t0, t0, 2
    sw      a0, 4(sp)
    add     t5, t3, t1          # 6a
    sw      t1, 8(sp)
    add     t1, t3, t2          # 7a
    sw      t2, 12(sp)
    sw      t3, 16(sp)
    srli    a1, a1, 1           # v_1
    sw      t4, 20(sp)
    add     t0, t0, sp
    sw      t5, 24(sp)
    andi    t2, a1, 28          # offset of digit 1
    sw      t1, 28(sp)
    li      t6, 4
    add     t2, t2, sp
    lw      a0, 0(t0)           # the product so far: table[digit 0]
    srli    a2, a1, 3           # digit 0, as MULU_DIGIT 0 without the add
    lw      t4, 0(t2)
    andi    t5, a2, 28
    bltu    a1, t6, .Lmulu_done
    add     t5, t5, sp
    MULU_DIGIT 1, a2, a1, t4, t2, t5, t1
    MULU_DIGIT 2, a1, a2, t2, t4, t1, t5
    MULU_DIGIT 3, a2, a1, t4, t2, t5, t1
    MULU_DIGIT 4, a1, a2, t2, t4, t1, t5
    MULU_DIGIT 5, a2, a1, t4, t2, t5, t1
    MULU_DIGIT 6, a1, a2, t2, t4, t1, t5
    MULU_DIGIT 7, a2, a1, t4, t2, t5, t1
    MULU_DIGIT 8, a1, a2, t2, t4, t1, t5
    slli    t3, t4, 27          # digit 9, and digit 10 = bits 30 and 31
    lw      t2, 0(t5)
    add     a0, a0, t3
    bltu    a2, t6, .Lmulu_done
    slli    t3, t2, 30
    addi    sp, sp, 32
    add     a0, a0, t3
    ret
.Lmulu_done:
    addi    sp, sp, 32
    ret
    .size quiz_mulu, .-quiz_mulu

    .globl quiz_qmul15
    .type quiz_qmul15, @function
// The same table as quiz_mulu, with no branch: a and b fit in 16 bits, so the
// product p = a * b fits in 32 bits and needs digits 0 to 4 of b (bits 0 to 14)
// and bit 15 as a sign: b = (b mod 2^15) - 2^15 when b < 0.
quiz_qmul15:                    # a0 = a * b in Q15, rounded, a tie away from zero
    addi    sp, sp, -32         # table[0..7] = 0, a, ..., 7a
    slli    t1, a0, 1           # 2a
    slli    t3, a0, 2           # 4a
    slli    a2, a1, 2           # a2 to a6: the table offsets of digits 0 to 4
    srli    a3, a1, 1
    srli    a4, a1, 4
    add     t2, t1, a0          # 3a
    add     t4, t3, a0          # 5a
    andi    a2, a2, 28
    andi    a3, a3, 28
    andi    a4, a4, 28
    add     t5, t3, t1          # 6a
    add     a2, a2, sp
    add     a3, a3, sp
    add     a4, a4, sp
    add     t6, t3, t2          # 7a
    sw      zero, 0(sp)
    srli    a5, a1, 7
    sw      a0, 4(sp)
    srli    a6, a1, 10
    sw      t1, 8(sp)
    andi    a5, a5, 28
    xor     t1, a0, a1          # p < 0 only when a and b differ in sign
    andi    a6, a6, 28
    sw      t2, 12(sp)
    add     a5, a5, sp
    srai    t1, t1, 31          #   t1 = -1 then, else 0 (p = 0 rounds to 0 anyway)
    add     a6, a6, sp
    sw      t3, 16(sp)
    lui     t0, 4               # t0 = 0x4000 (one half), one less when p < 0:
    slli    t2, a0, 15          #   then t0 >> 15 rounds a tie away from zero
    sw      t4, 20(sp)
    srai    a7, a1, 31          # a7 = b < 0 ? -1 : 0
    sw      t5, 24(sp)
    add     t0, t0, t1
    sw      t6, 28(sp)
    and     t2, t2, a7          # a << 15 when b < 0, else 0
    lw      a2, 0(a2)           # table[digit d]
    lw      a3, 0(a3)
    lw      a4, 0(a4)
    lw      a5, 0(a5)
    lw      a6, 0(a6)
    sub     t0, t0, t2          # bit 15 of b weighs -2^15
    slli    a3, a3, 3           # table[digit d] << 3d
    slli    a4, a4, 6
    slli    a5, a5, 9
    slli    a6, a6, 12
    add     t0, t0, a2
    add     a3, a3, a4
    add     a5, a5, a6
    addi    sp, sp, 32
    add     t0, t0, a3
    add     t0, t0, a5
    srai    a0, t0, 15          # an arithmetic shift: floor of t0 / 2^15
    ret
    .size quiz_qmul15, .-quiz_qmul15

    .globl quiz_udivmod
    .type quiz_udivmod, @function
// One quotient bit j of the long division: a0 is the remainder r, a1 is
// D = d << j, t1 the quotient. When r >= D, subtract D and set bit j of the
// quotient; then halve D for the next bit. Before bit j, r < 2 * D, so one
// subtraction is enough.
.macro DIV_BIT_LOW j            // bits 0 to 10: addi reaches 1 << 10
    bltu    a0, a1, 1f
    sub     a0, a0, a1
    addi    t1, t1, (1 << \j)
1:
    .if \j > 0
    srli    a1, a1, 1
    .endif
.endm

.macro DIV_BIT_HIGH j           // bits 12 to 31: lui makes 1 << j
    bltu    a0, a1, 1f
    sub     a0, a0, a1
    lui     t2, (1 << (\j - 12))
    add     t1, t1, t2
1:
    srli    a1, a1, 1
.endm

quiz_udivmod:                   # a0 = n / d, a1 = n % d (unsigned, d != 0)
    bltu    a0, a1, .Ludiv_small    # n < d: the quotient is 0
    la      t3, .Ludiv_table        # t3 = &table[0]
    li      t1, 0                   # t1 = the quotient
    // Find the top quotient bit i, the largest with (n >> i) >= d, by a
    // binary search: try i += 16, 8, 4, 2, 1. a1 becomes d << i, and t3 the
    // entry i of the table. (n >> k) >= (d << i) means (n >> (i + k)) >= d.
    .irp k, 16, 8, 4, 2, 1
    srli    t2, a0, \k
    bltu    t2, a1, 1f
    slli    a1, a1, \k
    addi    t3, t3, (4 * \k)
1:
    .endr
    lw      t2, 0(t3)               # jump to the code of bit i: the bits
    jr      t2                      #   above it of the quotient are 0
    .irp j, 31, 30, 29, 28, 27, 26, 25, 24, 23, 22, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12
.Ludiv_bit_\j:
    DIV_BIT_HIGH \j
    .endr
.Ludiv_bit_11:                      # 1 << 11 is too large for addi, too small for lui
    bltu    a0, a1, 1f
    sub     a0, a0, a1
    addi    t1, t1, 1024
    addi    t1, t1, 1024
1:
    srli    a1, a1, 1
    .irp j, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0
.Ludiv_bit_\j:
    DIV_BIT_LOW \j
    .endr
    mv      a1, a0                  # the remainder
    mv      a0, t1                  # the quotient
    ret
.Ludiv_small:
    mv      a1, a0                  # n % d = n
    li      a0, 0                   # n / d = 0
    ret
    .size quiz_udivmod, .-quiz_udivmod

    // The address of the code of each quotient bit, entry i for bit i. It is
    // data, so it lives in .rodata: no word of .text may be data.
    .section .rodata
    .p2align 2
.Ludiv_table:
    .irp j, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31
    .word   .Ludiv_bit_\j
    .endr
    .text

    .globl quiz_isqrt
    .type quiz_isqrt, @function
// One bit j of the root, digit by digit: a0 is the remainder r (x at the
// start), t1 the root q kept so that q + b is the trial value, b = 4^j. When
// r >= q + b, subtract it: then q = q / 2 + b, else q = q / 2.
.macro SQRT_BIT_HIGH last       // b in a1, for the bits 6 to 15
    add     t0, t1, a1
    srli    t1, t1, 1
    bltu    a0, t0, 1f
    sub     a0, a0, t0
    add     t1, t1, a1
1:
    .if \last == 0
    srli    a1, a1, 2
    .endif
.endm

.macro SQRT_BIT_LOW j           // b = 4^j a constant, for the bits 0 to 5
    addi    t0, t1, (1 << (2 * \j))
    srli    t1, t1, 1
    bltu    a0, t0, 1f
    sub     a0, a0, t0
    addi    t1, t1, (1 << (2 * \j))
1:
.endm

quiz_isqrt:                     # a0 = floor(sqrt(x)), a1 = x - a0 * a0
    beqz    a0, .Lisqrt_zero        # the root of 0 is 0, remainder 0
    la      t3, .Lisqrt_table       # t3 = &table[0]
    li      a1, 1                   # b = 4^0
    li      t1, 0                   # q = 0
    // Find the top bit i of the root, the largest with 4^i <= x, by a binary
    // search: try i += 8, 4, 2, 1. a1 becomes 4^i, and t3 the entry i of the
    // table. (x >> 2k) >= 4^i means x >= 4^(i + k).
    .irp k, 8, 4, 2, 1
    srli    t2, a0, (2 * \k)
    bltu    t2, a1, 1f
    slli    a1, a1, (2 * \k)
    addi    t3, t3, (4 * \k)
1:
    .endr
    lw      t2, 0(t3)               # jump to the code of bit i: the bits
    jr      t2                      #   above it of the root are 0
    .irp j, 15, 14, 13, 12, 11, 10, 9, 8, 7
.Lisqrt_bit_\j:
    SQRT_BIT_HIGH 0
    .endr
.Lisqrt_bit_6:
    SQRT_BIT_HIGH 1                 # the last b in a register: no shift after
    .irp j, 5, 4, 3, 2, 1, 0
.Lisqrt_bit_\j:
    SQRT_BIT_LOW \j
    .endr
    mv      a1, a0                  # the remainder x - q * q
    mv      a0, t1                  # the root
    ret
.Lisqrt_zero:
    li      a1, 0
    ret
    .size quiz_isqrt, .-quiz_isqrt

    // The address of the code of each root bit, entry i for bit i, in the
    // read-only data like the table of the division.
    .section .rodata
    .p2align 2
.Lisqrt_table:
    .irp j, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    .word   .Lisqrt_bit_\j
    .endr
    .text

    .globl quiz_smin
    .type quiz_smin, @function
quiz_smin:                      # a0 = the smaller of a0 and a1 (signed)
    slt     t0, a0, a1          # t0 = a < b ? 1 : 0
    addi    t0, t0, -1          # t0 = a < b ? 0 : 0xFFFFFFFF, a mask
    xor     t1, a0, a1          # t1 = a ^ b
    and     t1, t1, t0          # t1 = a < b ? 0 : a ^ b
    xor     a0, a0, t1          # a0 = a < b ? a : a ^ (a ^ b) = b
    ret
    .size quiz_smin, .-quiz_smin

    .globl quiz_clz5
    .type quiz_clz5, @function
quiz_clz5:                      # a0 = the leading zeros of a0 (a0 != 0)
    // Two branches find the top byte of v that is not zero, then a table of
    // 256 bytes gives the leading zeros of that byte: 8 * (bytes above) + clz8.
    srli    t0, a0, 16
    beqz    t0, .Lclz_low           # bits 31 to 16 are zero
    srli    t1, a0, 24
    beqz    t1, .Lclz_byte2         # byte 3 is zero, byte 2 is not
    lui     t2, %hi(.Lclz8)         # byte 3: t1 = v >> 24, 1 to 255
    add     t1, t1, t2
    lbu     a0, %lo(.Lclz8)(t1)     # a0 = clz8[t1]
    ret
.Lclz_byte2:                        # t0 = v >> 16, 1 to 255
    lui     t2, %hi(.Lclz8)
    add     t0, t0, t2
    lbu     a0, %lo(.Lclz8)(t0)
    addi    a0, a0, 8
    ret
.Lclz_low:
    srli    t1, a0, 8
    beqz    t1, .Lclz_byte0         # byte 1 is zero too
    lui     t2, %hi(.Lclz8)         # byte 1: t1 = v >> 8, 1 to 255
    add     t1, t1, t2
    lbu     a0, %lo(.Lclz8)(t1)
    addi    a0, a0, 16
    ret
.Lclz_byte0:                        # a0 = v, 1 to 255
    lui     t2, %hi(.Lclz8)
    add     a0, a0, t2
    lbu     a0, %lo(.Lclz8)(a0)
    addi    a0, a0, 24
    ret
    .size quiz_clz5, .-quiz_clz5

    // clz8[v] = the leading zeros of the byte v = how many of 1, 2, 4, ...,
    // 128 are above v (clz8[0] = 8 is never read). A comparison of the
    // assembler is -1 when true, hence the minus sign.
    .section .rodata
.Lclz8:
    .set    v, 0
    .rept   256
    .byte   -((v < 1) + (v < 2) + (v < 4) + (v < 8) + (v < 16) + (v < 32) + (v < 64) + (v < 128))
    .set    v, v + 1
    .endr
    .text
