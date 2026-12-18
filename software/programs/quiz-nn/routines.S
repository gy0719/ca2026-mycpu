// SPDX-License-Identifier: MIT
// quiz-nn: write the routines of Problem E of the quiz here, in RV32I assembly.
// The contracts are in quiz-nn.h; the checks in main.c say what each routine
// must compute, and `make -C <task> quiz` prints what it costs.
//
// Rules: base RV32I only (no M, no CSR, no ecall: scripts/quiz-check.py reads this
// object file); a0 and a1 carry the arguments and the results; s0 to s11 and sp
// must come back as they were; a routine may call another one of this file.
// quiz_states (the array of states) is defined by main.c: use
// lui/addi with %hi(quiz_states) and %lo(quiz_states). The tables of the network
// come in through the pointer in a1 of quiz_net.
// Every routine below returns zeros, so every check fails until you replace it.

    .text

// One bit of a shift-and-add product: when bit `mask` of m is set, add
// c << shift to acc. tmp is a scratch register.
.macro NN_BIT acc, c, m, mask, shift, tmp
    andi    \tmp, \m, \mask
    beqz    \tmp, 1f
    .if \shift == 0
    add     \acc, \acc, \c
    .else
    slli    \tmp, \c, \shift
    add     \acc, \acc, \tmp
    .endif
1:
.endm

// acc = c * m for m from 0 to 1023 (bits 0 to 9); bit 0 without a branch,
// which also sets acc.
.macro NN_MUL10 acc, c, m, tmp
    andi    \tmp, \m, 1
    neg     \tmp, \tmp          # 0 or 0xFFFFFFFF
    and     \acc, \tmp, \c      # acc = bit 0 ? c : 0
    NN_BIT  \acc, \c, \m, 2, 1, \tmp
    NN_BIT  \acc, \c, \m, 4, 2, \tmp
    NN_BIT  \acc, \c, \m, 8, 3, \tmp
    NN_BIT  \acc, \c, \m, 16, 4, \tmp
    NN_BIT  \acc, \c, \m, 32, 5, \tmp
    NN_BIT  \acc, \c, \m, 64, 6, \tmp
    NN_BIT  \acc, \c, \m, 128, 7, \tmp
    NN_BIT  \acc, \c, \m, 256, 8, \tmp
    NN_BIT  \acc, \c, \m, 512, 9, \tmp
.endm

// acc = c * m for m from 0 to 8191 (bits 0 to 12); m is kept, hi is a
// scratch register for its bits 11 and 12 (andi masks stop at 1024).
.macro NN_MUL13 acc, c, m, tmp, hi
    NN_MUL10 \acc, \c, \m, \tmp
    NN_BIT  \acc, \c, \m, 1024, 10, \tmp
    srli    \hi, \m, 11
    NN_BIT  \acc, \c, \hi, 1, 11, \tmp
    NN_BIT  \acc, \c, \hi, 2, 12, \tmp
.endm

    .globl quiz_rank
    .type quiz_rank, @function
quiz_rank:                      # a0 = p * 1197 + o, p = a0, o = a1
    // 1197 = 9 * 133 = (8 + 1) * (128 + 4 + 1)
    slli    t0, a0, 3
    add     a0, a0, t0          # a0 = 9p
    slli    t0, a0, 7
    slli    t1, a0, 2
    add     t0, t0, t1
    add     a0, a0, t0          # a0 = 9p * 133 = 1197p
    add     a0, a0, a1          # + o
    ret
    .size quiz_rank, .-quiz_rank

    .globl quiz_slot
    .type quiz_slot, @function
quiz_slot:                      # a0 = quiz_states + 130 * i, i = a0
    lui     t0, %hi(quiz_states)
    slli    t1, a0, 7           # 130 i = 128 i + 2 i
    slli    a0, a0, 1
    addi    t0, t0, %lo(quiz_states)  # the address, three after its lui
    add     a0, a0, t1
    add     a0, a0, t0
    ret
    .size quiz_slot, .-quiz_slot

    .globl quiz_state_copy
    .type quiz_state_copy, @function
quiz_state_copy:                # element dst = element src, dst = a0, src = a1 (even)
    // The two addresses quiz_states + 130 * i, the steps of the two
    // interleaved so that each value is used two or more instructions later.
    lui     t0, %hi(quiz_states)
    slli    t1, a1, 7           # src: 128 * src
    slli    t2, a1, 1           #      2 * src
    addi    t0, t0, %lo(quiz_states)
    slli    t3, a0, 7           # dst: 128 * dst
    add     a1, t1, t2          # src: 130 * src
    slli    t4, a0, 1           # dst: 2 * dst
    add     t3, t3, t0          # dst: quiz_states + 128 * dst
    add     a1, a1, t0          # src address
    add     a0, t3, t4          # dst address
    // 130 bytes = 32 words and one halfword; an even element starts at a
    // multiple of 260, so both addresses are 4-byte aligned. Eight loads,
    // then the eight stores: each word is stored eight instructions after
    // its load, so no load-use stall.
    .irp g, 0, 1, 2, 3
    .set    off, 32 * \g
    .irp r, a2, a3, a4, a5, a6, a7, t5, t6
    lw      \r, off(a1)
    .set    off, off + 4
    .endr
    .if \g == 3
    lh      t1, 128(a1)         # the last halfword
    .endif
    .set    off, 32 * \g
    .irp r, a2, a3, a4, a5, a6, a7, t5, t6
    sw      \r, off(a0)
    .set    off, off + 4
    .endr
    .endr
    sh      t1, 128(a0)
    ret
    .size quiz_state_copy, .-quiz_state_copy

    .globl quiz_mul16
    .type quiz_mul16, @function
quiz_mul16:                     # a0 = a * b, a = a0, b = a1 from -4096 to 4096
    srai    t2, a1, 31          # b < 0: negate both, the product stays
    xor     a1, a1, t2
    sub     a1, a1, t2          # a1 = |b|, 0 to 4096: bits 0 to 12
    xor     a0, a0, t2
    sub     a0, a0, t2
    andi    t1, a1, 1           # bit 0 without a branch
    neg     t1, t1
    and     t0, t1, a0
    NN_BIT  t0, a0, a1, 2, 1, t1
    NN_BIT  t0, a0, a1, 4, 2, t1
    NN_BIT  t0, a0, a1, 8, 3, t1
    .irp g, 1, 2
    srli    a1, a1, 4           # the next four bits of |b|
    beqz    a1, .Lmul16_done    # nothing left to add
    NN_BIT  t0, a0, a1, 1, (4 * \g), t1
    NN_BIT  t0, a0, a1, 2, (4 * \g + 1), t1
    NN_BIT  t0, a0, a1, 4, (4 * \g + 2), t1
    NN_BIT  t0, a0, a1, 8, (4 * \g + 3), t1
    .endr
    srli    a1, a1, 4           # bit 12, set only for |b| = 4096
    NN_BIT  t0, a0, a1, 1, 12, t1
.Lmul16_done:
    mv      a0, t0
    ret
    .size quiz_mul16, .-quiz_mul16

    .globl quiz_net
    .type quiz_net, @function
quiz_net:                       # a0 = the sine of u in Q4.12, u = a0, tables at a1
    // a1 walks W[j] (j = 0 to 7); B[j] is 16 bytes further, V[j] 32.
    lh      a2, 48(a1)          # acc = B2 * 4096
    slli    a2, a2, 12
    addi    a3, a1, 16          # the end of W
    addi    a6, a1, 50          # TAB
    lui     a4, 4               # 16384
    lui     a5, 8
    addi    a5, a5, -1          # 32767
.Lnet_neuron:
    lh      a7, 0(a1)           # W[j]
    NN_MUL13 t0, a7, a0, t1, t2 # t0 = W[j] * u, u from 0 to 4096
    srai    t0, t0, 12
    lh      t1, 16(a1)          # B[j]
    add     t0, t0, t1          # z = ((W[j] * u) >> 12) + B[j]
    // act(z): t = z + 16384 clamped to 0..32767, i = t >> 10, f = t & 1023,
    // act = TAB[i] + (((TAB[i + 1] - TAB[i]) * f) >> 10)
    add     t0, t0, a4
    bgez    t0, 1f
    li      t0, 0
1:
    bge     a5, t0, 2f
    mv      t0, a5
2:
    srli    t1, t0, 9
    andi    t1, t1, -2          # 2 * i, the byte offset of TAB[i]
    add     t1, t1, a6
    lh      t2, 0(t1)           # TAB[i]
    lh      t1, 2(t1)           # TAB[i + 1]
    sub     t1, t1, t2
    andi    t0, t0, 1023        # f
    NN_MUL10 t3, t1, t0, t4     # t3 = (TAB[i + 1] - TAB[i]) * f
    srai    t3, t3, 10
    add     t3, t3, t2          # act, -4096 to 4096
    lh      t1, 32(a1)          # V[j]
    srai    t2, t3, 31          # act < 0: negate act and V, the product stays
    xor     t3, t3, t2
    sub     t3, t3, t2
    xor     t1, t1, t2
    sub     t1, t1, t2
    NN_MUL13 t4, t1, t3, t5, t6 # t4 = V[j] * act
    add     a2, a2, t4
    addi    a1, a1, 2           # the next neuron
    bne     a1, a3, .Lnet_neuron
    srai    a0, a2, 12          # acc >> 12
    ret
    .size quiz_net, .-quiz_net

    .globl quiz_dfs
    .type quiz_dfs, @function
quiz_dfs:                       # a0 = sum over m = n..0 of (x ^ m), n = a0, x = a1
    // dfs(0, x) = x; dfs(n, x) = dfs(n - 1, x) + (x ^ n). Every level keeps ra
    // and x ^ n in a frame of 16 bytes across the call; x stays in a1, which
    // no level writes. Only the last level takes the branch, and every value
    // is used two or more instructions after the one that makes it, so that
    // no pipeline stalls on it.
    beqz    a0, .Ldfs_last
    addi    sp, sp, -16
    xor     t0, a0, a1          # x ^ n, kept for after the call
    addi    a0, a0, -1
    sw      ra, 0(sp)
    sw      t0, 4(sp)
    jal     ra, quiz_dfs        # a0 = dfs(n - 1, x)
    lw      t0, 4(sp)
    lw      ra, 0(sp)
    addi    sp, sp, 16
    add     a0, a0, t0
    ret
.Ldfs_last:
    mv      a0, a1              # dfs(0, x) = x
    ret
    .size quiz_dfs, .-quiz_dfs
