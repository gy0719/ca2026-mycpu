// SPDX-License-Identifier: MIT
// T4 Q2: the ALU-load (address) sequence in a loop. Each iteration computes
// the address of cell with add (a1 = t1 + t1, t1 = cell / 2) and loads the word
// there through a1 at once:
//     add  a1, t1, t1
//     lw   s0, 0(a1)
// Every other operand in the loop is read at distance 3 or more from the
// instruction that writes it, so the only stall in the loop is that of the lw,
// and the only flush is the taken bnez at its end. main returns 0 when the
// sum of the 100 loaded words is 700, 1 otherwise.

    .equ    N, 100

    .text
    .globl main
    .type main, @function
main:
    addi    sp, sp, -16
    sw      ra, 12(sp)
    la      t1, cell
    srli    t1, t1, 1           // t1 + t1 is the address of cell
    li      t3, N               // iterations left
    li      t5, 0               // sum of the loaded words
loop:
    add     a1, t1, t1          // producer: the address, ready at the end of EX
    lw      s0, 0(a1)           // consumer: needs a1 as its address in EX
    addi    t3, t3, -1
    nop
    add     t5, t5, s0          // s0 at distance 3 from the lw
    bnez    t3, loop            // t3 at distance 3 from the addi
    li      t6, 7 * N
    bne     t5, t6, 1f
    la      a0, ok
    call    puts
    li      a0, 0
    j       2f
1:
    la      a0, bad
    call    puts
    li      a0, 1
2:
    lw      ra, 12(sp)
    addi    sp, sp, 16
    ret
    .size main, . - main

    .data
    .balign 4
cell:
    .word   7

    .section .rodata
ok:
    .string "alu-load: 100 loads through add a1, t1, t1, sum 700"
bad:
    .string "alu-load: wrong sum"
