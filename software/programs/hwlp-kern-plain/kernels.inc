// SPDX-License-Identifier: MIT
// The six kernels of the hardware loop measurement, once for all three forms
// (hwlp-kern-plain, hwlp-kern, hwlp-kern-unroll4). The kernels.S of each form
// defines the loop control and then includes this file:
//
//   loop0 kernel, count          the innermost loop: `count` times the body
//                                inner_<kernel>, between the labels
//                                body_<kernel>_0 and end_<kernel>_0
//   loop1_begin kernel, count    the loop around it, between body_<kernel>_1
//   loop1_end kernel             and end_<kernel>_1
//
// So the bodies of the three forms are the same by construction, and only loop
// control differs. scripts/hwlp/same-bodies.py checks it in the ELF files.
//
// Every kernel is void f(uint32_t *out, const uint32_t *a, const uint32_t *b),
// a leaf that uses only temporary and argument registers. t6 and t5 count the
// iterations of loop 0 and loop 1 in the plain form (in hwlp-kern they only hand
// the count to cv.setup), and t3 the remainder of the unrolled one; t4 counts a loop that stays in software in every form. No
// body uses these four registers.
//
// The rules of a hardware loop hold in every body: at least 3 instructions, no
// branch, and at least 2 instructions behind the inner loop in an outer one.

// ---------------------------------------------------------------------------
// The innermost bodies

    // copy: *out++ = *a++
    .macro  inner_copy
    lw      t0, 0(a1)
    addi    a1, a1, 4
    sw      t0, 0(a0)
    addi    a0, a0, 4
    .endm

    // short: three dependent additions
    .macro  inner_short
    addi    t2, t2, 1
    addi    t2, t2, 2
    addi    t2, t2, 3
    .endm

    // crc: one bit of the reflected CRC-32; the mask is all ones when the bit
    // that leaves is 1 (t2 = crc, a3 = the polynomial)
    .macro  inner_crc
    andi    t0, t2, 1
    srli    t2, t2, 1
    neg     t0, t0
    and     t0, t0, a3
    xor     t2, t2, t0
    .endm

#ifdef __riscv_mul
    // dot, fir, matmul: t2 += *p * *q, and both pointers move on
    .macro  multiply_add p, p_step, q, q_step
    lw      t0, 0(\p)
    lw      t1, 0(\q)
    addi    \p, \p, \p_step
    addi    \q, \q, \q_step
    mul     t0, t0, t1
    add     t2, t2, t0
    .endm

    .macro  inner_dot
    multiply_add a1, 4, a2, 4
    .endm

    // the taps forward (a3), the samples backward (a4)
    .macro  inner_fir
    multiply_add a3, 4, a4, -4
    .endm

    // along a row of A (a3), down a column of B (a4)
    .macro  inner_matmul
    multiply_add a3, 4, a4, 64
    .endm
#endif

// ---------------------------------------------------------------------------
// The kernels

    .macro  function name
    .globl  \name
    .type   \name, @function
\name:
    .endm

    .text

// out[i] = a[i], 256 words
function kern_copy
    loop0   copy, 256
    ret
    .size   kern_copy, . - kern_copy

// 64 times (in software) a loop of 4 iterations: the cost of entering a loop
function kern_short
    li      t2, 0
    li      t4, 64
body_short_1:
    loop0   short, 4
end_short_1:
    addi    t4, t4, -1
    bnez    t4, body_short_1
    sw      t2, 0(a0)
    ret
    .size   kern_short, . - kern_short

// out[0] = the CRC-32 of the first 256 bytes of a. The next byte is loaded
// at the end of the outer body, so that two instructions stand behind the inner
// loop; the last of these loads reads byte 256, which is not used.
function kern_crc
    li      a3, 0xedb88320
    li      t2, -1
    lbu     t1, 0(a1)
    loop1_begin crc, 256
    xor     t2, t2, t1
    loop0   crc, 8
    lbu     t1, 1(a1)
    addi    a1, a1, 1
    loop1_end crc
    not     t2, t2
    sw      t2, 0(a0)
    ret
    .size   kern_crc, . - kern_crc

#ifdef __riscv_mul

// out[0] = the sum of a[i] * b[i], 256 elements
function kern_dot
    li      t2, 0
    loop0   dot, 256
    sw      t2, 0(a0)
    ret
    .size   kern_dot, . - kern_dot

// out[n] = the sum over k < 16 of b[k] * a[n - k], 256 samples; the caller has
// 15 zeros in front of a[0]
function kern_fir
    loop1_begin fir, 256
    mv      a3, a2
    mv      a4, a1
    li      t2, 0
    loop0   fir, 16
    sw      t2, 0(a0)
    addi    a0, a0, 4
    addi    a1, a1, 4
    loop1_end fir
    ret
    .size   kern_fir, . - kern_fir

// out = a * b, 16 x 16 words, row by row (the rows in software)
function kern_matmul
    li      t4, 16
body_matmul_2:
    mv      a5, a2                  // the column of B
    loop1_begin matmul, 16
    mv      a3, a1
    mv      a4, a5
    li      t2, 0
    loop0   matmul, 16
    sw      t2, 0(a0)
    addi    a0, a0, 4
    addi    a5, a5, 4
    loop1_end matmul
    addi    a1, a1, 64
end_matmul_2:
    addi    t4, t4, -1
    bnez    t4, body_matmul_2
    ret
    .size   kern_matmul, . - kern_matmul

#endif
