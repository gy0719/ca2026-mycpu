// SPDX-License-Identifier: MIT
// Assembler macros for the eight hardware loop instructions (Xcvhwlp) of
// CV32E40P v1.8.3, which the assembler of the pinned toolchain does not know
// (docs/source/instruction_set_extensions.rst, "Hardware Loops"):
//
//     31      20 19   15 14  12 11    8  7  6      0
//    | uimmL    | rs1   | 100  | funct4 | L | 0101011 |
//
//   macro                      funct4  effect
//   cv_starti L, label            0    lpstart[L] = label
//   cv_start  L, rs1              1    lpstart[L] = rs1
//   cv_endi   L, label            2    lpend[L]   = label
//   cv_end    L, rs1              3    lpend[L]   = rs1
//   cv_counti L, count            4    lpcount[L] = count
//   cv_count  L, rs1              5    lpcount[L] = rs1
//   cv_setupi L, count, end       6    lpstart[L] = pc + 4, lpend[L] = end,
//                                      lpcount[L] = count
//   cv_setup  L, rs1, end         7    the same, with lpcount[L] = rs1
//
// L is 0 (the inner loop) or 1, and count a constant from 0 to 4095. `end` is a
// label behind the last instruction of the body. A label becomes the distance
// from the instruction in words: 0 to 4095, but only 0 to 31 in cv_setupi, so a
// body of at most 30 instructions. For example, `cv_setupi 0, 10, 1f` before
// three instructions and `1:` is 0x00a2462b.
//
// The macros check L, count and the register. They cannot check a distance: the
// address of a later label is not known yet, and a distance that does not fit
// would silently give another loop. So each instruction with a label also puts
// its address and the label's into the section .hwlp.labels, which is not
// loaded, and scripts/hwlp/check-elf.py compares them with the encoding.

#pragma once

#ifndef __ASSEMBLER__
#error "hwlp.h is for assembly files"
#endif

// clang-format off: the rest is assembly, not C

// The number of each register, by both of its names.
    .irp n, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, \
            19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31
    .equ    .Lhwlp_x\n, \n
    .endr
    .equ    .Lhwlp_number, 0
    .irp name, zero, ra, sp, gp, tp, t0, t1, t2, s0, s1, a0, a1, a2, a3, a4, \
               a5, a6, a7, s2, s3, s4, s5, s6, s7, s8, s9, s10, s11, t3, t4, \
               t5, t6
    .equ    .Lhwlp_\name, .Lhwlp_number
    .equ    .Lhwlp_number, .Lhwlp_number + 1
    .endr
    .equ    .Lhwlp_fp, 8

// One instruction from its fields.
    .macro  hwlp_word l, funct4, rs1, uimm
    .if     (\l) != 0 && (\l) != 1
    .error  "the hardware loop must be 0 or 1"
    .endif
    .option push
    .option norvc
    .option norelax
    .word   (\uimm) << 20 | (\rs1) << 15 | 4 << 12 | (\funct4) << 8 | \
            (\l) << 7 | 0x2b
    .option pop
    .endm

// The same, with the distance to a label at bit `shift` of the word.
    .macro  hwlp_word_label l, funct4, rs1, uimm, label, shift, mask
.Lhwlp_pc\@:
    hwlp_word \l, \funct4, \
              (\rs1) | (((\label - .Lhwlp_pc\@) >> 2) & (\mask)) << (\shift), \
              \uimm
    .pushsection .hwlp.labels, "", @progbits
    .word   .Lhwlp_pc\@, \label
    .popsection
    .endm

    .macro  hwlp_check_count count
    .if     (\count) < 0 || (\count) > 4095
    .error  "the count must be from 0 to 4095"
    .endif
    .endm

    .macro  hwlp_check_register rs1
    .ifndef .Lhwlp_\rs1
    .error  "\rs1 is not a register"
    .endif
    .endm

    .macro  cv_starti l, label
    hwlp_word_label \l, 0, 0, 0, \label, 5, 0xfff
    .endm

    .macro  cv_start l, rs1
    hwlp_check_register \rs1
    hwlp_word \l, 1, .Lhwlp_\rs1, 0
    .endm

    .macro  cv_endi l, label
    hwlp_word_label \l, 2, 0, 0, \label, 5, 0xfff
    .endm

    .macro  cv_end l, rs1
    hwlp_check_register \rs1
    hwlp_word \l, 3, .Lhwlp_\rs1, 0
    .endm

    .macro  cv_counti l, count
    hwlp_check_count \count
    hwlp_word \l, 4, 0, \count
    .endm

    .macro  cv_count l, rs1
    hwlp_check_register \rs1
    hwlp_word \l, 5, .Lhwlp_\rs1, 0
    .endm

    .macro  cv_setupi l, count, end
    hwlp_check_count \count
    hwlp_word_label \l, 6, 0, \count, \end, 0, 31
    .endm

    .macro  cv_setup l, rs1, end
    hwlp_check_register \rs1
    hwlp_word_label \l, 7, .Lhwlp_\rs1, 0, \end, 5, 0xfff
    .endm
