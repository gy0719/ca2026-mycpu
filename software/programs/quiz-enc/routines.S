// SPDX-License-Identifier: MIT
// quiz-enc: write the instruction builders of Problem A of the quiz here, in RV32I
// assembly. The contracts are in quiz-enc.h; the checks in main.c say what each
// routine must return, and `make -C <task> quiz` prints what it costs.
//
// Rules: base RV32I only (no M, no CSR, no ecall: scripts/quiz-check.py reads this
// object file); the arguments are in a0, a1, ... and the word comes back in a0; s0 to
// s11 and sp must come back as they were; a routine may call another one of this file.
// Every routine below returns zero, so every check fails until you replace it.

    .text

    .globl quiz_mk_i
    .type quiz_mk_i, @function
quiz_mk_i:                      # a0 = opcode, a1 = funct3, a2 = rd, a3 = rs1, a4 = imm (12 bits)
    // Two chains of or that the shifts feed in turn, so that a value is used
    // two or more instructions after the one that makes it where it can be.
    slli    a4, a4, 20          # imm[11:0] -> w[31:20]; the bits above 11 fall out
    slli    a3, a3, 15          # rs1 -> w[19:15]
    slli    a1, a1, 12          # funct3 -> w[14:12]
    or      a0, a0, a4          # opcode stays in w[6:0]
    slli    a2, a2, 7           # rd -> w[11:7]
    or      a3, a3, a1
    or      a0, a0, a2
    or      a0, a0, a3
    ret
    .size quiz_mk_i, .-quiz_mk_i

    .globl quiz_mk_s
    .type quiz_mk_s, @function
quiz_mk_s:                      # a0 = funct3, a1 = rs1, a2 = rs2, a3 = imm (-2048 to 2047)
    srli    t0, a3, 5           # imm[11:5] (and the sign bits above) at bit 0
    slli    t0, t0, 25          # imm[11:5] -> w[31:25]; the sign bits fall out
    andi    t1, a3, 31          # imm[4:0] alone: the sign bits must not reach
    slli    t1, t1, 7           #   funct3 or rs1; -> w[11:7]
    slli    a2, a2, 20          # rs2 -> w[24:20]
    slli    a1, a1, 15          # rs1 -> w[19:15]
    slli    a0, a0, 12          # funct3 -> w[14:12]
    or      a0, a0, t0
    or      a0, a0, t1
    or      a0, a0, a2
    or      a0, a0, a1
    ori     a0, a0, 0x23        # the opcode of a store
    ret
    .size quiz_mk_s, .-quiz_mk_s

    .globl quiz_mk_b
    .type quiz_mk_b, @function
quiz_mk_b:                      # a0 = funct3, a1 = rs1, a2 = rs2, a3 = off (even, -4096 to 4094)
    // off is from -4096 to 4094, so its bits 12 to 31 are all off[12], the
    // sign. Shifted left by 7, bit 24 (the sign) lands in w[31] and off[4:1]
    // in w[11:8]: one shift and one mask place both.
    // The steps of the fields are interleaved, and the or joins two chains,
    // so that a value is used two or more instructions after it is made.
    lui     t2, 0x80001
    andi    t0, a3, 0x7E0       # off[10:5]
    slli    t1, a3, 7           # off[12] -> w[31], off[4:1] -> w[11:8]
    addi    t2, t2, -256        # t2 = 0x80000F00: w[31] and w[11:8]
    srli    t3, a3, 4           # off[11] -> bit 7
    slli    t0, t0, 20          # off[10:5] -> w[30:25]
    and     t1, t1, t2
    andi    t3, t3, 0x80        # off[11] alone: w[7]
    slli    a2, a2, 20          # rs2 -> w[24:20]
    slli    a1, a1, 15          # rs1 -> w[19:15]
    slli    a0, a0, 12          # funct3 -> w[14:12]
    or      t0, t0, t1
    or      a2, a2, a1
    or      a0, a0, t3
    ori     t0, t0, 0x63        # the opcode of a branch
    or      a0, a0, a2
    or      a0, a0, t0
    ret
    .size quiz_mk_b, .-quiz_mk_b

    .globl quiz_mk_j
    .type quiz_mk_j, @function
quiz_mk_j:                      # a0 = rd, a1 = off (even, -1048576 to 1048574)
    // off is from -2^20 to 2^20 - 2, so off[20] is its sign: bit 31 of a1.
    // off[20] and off[19:12] are already where the word wants them.
    // The three fields are made side by side, then joined in two chains.
    lui     t0, 0x800FF         # t0 = 0x800FF000: bit 31 and bits 19 to 12
    slli    t1, a1, 21          # off[10:0] at bits 31 to 21
    srli    t2, a1, 11          # off[11] at bit 0
    and     t0, a1, t0          # off[20] -> w[31], off[19:12] -> w[19:12]
    srli    t1, t1, 1           # off[10:1] -> w[30:21] (off[0] = 0 at w[20])
    andi    t2, t2, 1           # off[11] alone
    slli    a0, a0, 7           # rd -> w[11:7]
    ori     t0, t0, 0x6F        # the opcode of jal
    slli    t2, t2, 20          # off[11] -> w[20]
    or      a0, a0, t1
    or      t0, t0, t2
    or      a0, a0, t0
    ret
    .size quiz_mk_j, .-quiz_mk_j

    .globl quiz_mk_u
    .type quiz_mk_u, @function
quiz_mk_u:                      # a0 = opcode (lui 0x37, auipc 0x17), a1 = rd, a2 = imm20
    slli    a2, a2, 12          # imm20 -> w[31:12]
    slli    a1, a1, 7           # rd -> w[11:7]
    or      a0, a0, a2          # opcode stays in w[6:0]
    or      a0, a0, a1
    ret
    .size quiz_mk_u, .-quiz_mk_u
