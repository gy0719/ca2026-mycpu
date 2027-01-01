<!-- SPDX-License-Identifier: MIT -->
# Specification of the hardware loops

These are the rules of the Xcvhwlp instructions on MyCPU. The golden model and the RTL both follow
them. They say what a program sees; the cycles are in [model.md](model.md).

The instructions, the CSRs and the constraints are those of CV32E40P at tag `cv32e40p_v1.8.3`. Its
files are cited by line:

| Short name | File |
|---|---|
| HWLP | `docs/source/corev_hw_loop.rst` |
| ISA | `docs/source/instruction_set_extensions.rst` |
| CSR | `docs/source/control_status_registers.rst` |
| DEC | `rtl/cv32e40p_decoder.sv` |

With `HWLP=0` none of this exists: opcode `0101011` and the six CSRs are illegal, as in the
unmodified T4.

## State

There are two loops, L = 0 and L = 1. Loop 0 is the inner loop of a nest (HWLP 35-39). Each has three
32-bit registers, which are 0 after reset (CSR 360-419):

| Register | Meaning | Source |
|---|---|---|
| `lpstart[L]` | address of the first body instruction; bits 1 and 0 are always 0 | HWLP 30-31, ISA 366 |
| `lpend[L]` | address of the instruction behind the last one of the body; bits 1 and 0 are always 0 | HWLP 31-32, ISA 366 |
| `lpcount[L]` | iterations that are left, the current one included | HWLP 32-33 |

The last body instruction is therefore at `lpend[L] - 4`. Addresses are unsigned and wrap at 2^32.

## Rule 1: instructions and CSRs

    31        20 19   15 14  12 11     8  7  6       0
    |  uimmL    |  rs1  |  100 | funct4 | L | 0101011 |

| funct4 | Instruction | `lpstart[L]` | `lpend[L]` | `lpcount[L]` | Field that must be 0 |
|---|---|---|---|---|---|
| 0 | `cv.starti L, uimmL` | pc + 4 uimmL | | | rs1 |
| 1 | `cv.start L, rs1` | rs1 | | | uimmL |
| 2 | `cv.endi L, uimmL` | | pc + 4 uimmL | | rs1 |
| 3 | `cv.end L, rs1` | | rs1 | | uimmL |
| 4 | `cv.counti L, uimmL` | | | uimmL | rs1 |
| 5 | `cv.count L, rs1` | | | rs1 | uimmL |
| 6 | `cv.setupi L, uimmL, uimmS` | pc + 4 | pc + 4 uimmS | uimmL | |
| 7 | `cv.setup L, rs1, uimmL` | pc + 4 | pc + 4 uimmL | rs1 | |

An empty cell means that the register keeps its value (ISA 384-419, encoding ISA 429-449).

* `uimmL` has 12 bits, unsigned. `uimmS` is the rs1 field, 5 bits, unsigned, so the body of a
  `cv.setupi` has at most 30 instructions.
* `cv.start` and `cv.end` ignore bits 1 and 0 of rs1 (ISA 367).
* No instruction writes an integer register. Bit 7 is L, not a part of `rd`.
* Every other word of opcode `0101011` is an illegal instruction: another funct3, funct4 from 8 to 15
  (DEC 2005-2007), or a nonzero value in a field that must be 0 (DEC 1943, 1952, 1959, 1968, 1976
  and 1985). Other funct3 values are other extensions of CV32E40P, which MyCPU does not have.

| CSR | 0xCC0 | 0xCC1 | 0xCC2 | 0xCC4 | 0xCC5 | 0xCC6 |
|---|---|---|---|---|---|---|
| Register | `lpstart0` | `lpend0` | `lpcount0` | `lpstart1` | `lpend1` | `lpcount1` |

* The CSRs are read-only (CSR 106-129). A CSR instruction that writes one is an illegal instruction
  (HWLP 98, DEC 2918-2924): `csrrw` and `csrrwi` always, and `csrrs`, `csrrc`, `csrrsi` and `csrrci`
  when their rs1 or immediate field is not 0. This is the rule of T3 for every read-only CSR.
* `0xCC3` does not exist. Any access to it, a read included, is an illegal instruction.
* An illegal instruction changes no loop register, and `mtval` is its word, as in T3.

## Rule 2: the end of an iteration

When an instruction retires, its next pc is decided by the first line that holds:

| | Condition | Next pc | Count |
|---|---|---|---|
| a | pc = `lpend[0] - 4` and `lpcount[0]` > 1 | `lpstart[0]` | `lpcount[0]` - 1 |
| b | pc = `lpend[0] - 4` and `lpcount[0]` = 1 | pc + 4 | `lpcount[0]` becomes 0 |
| c | pc = `lpend[1] - 4` and `lpcount[1]` > 1 | `lpstart[1]` | `lpcount[1]` - 1 |
| d | pc = `lpend[1] - 4` and `lpcount[1]` = 1 | pc + 4 | `lpcount[1]` becomes 0 |
| e | otherwise | as without hardware loops | none |

Sources: the count falls each time the last body instruction executes (HWLP 30-33), and loop 0 comes
first (HWLP 38-39).

* At most one count changes per instruction.
* The registers in the conditions are those before the instruction. So a `csrr` of a count at the end
  of a body reads the value before the decrement, and an instruction that activates a loop is not
  an iteration of it.
* The rule holds for every instruction that may stand there, also for a setup instruction of the
  other loop.
* The retire record of the last body instruction carries this next pc.

Example, `cv.setupi 0, 3, end` at address 0x100 in front of three instructions, so `lpstart0` = 0x104
and `lpend0` = 0x110:

| Retired pc | `lpcount0` before | Next pc | `lpcount0` after |
|---|---|---|---|
| 0x100 | 0 | 0x104 | 3 |
| 0x104, 0x108 | 3 | pc + 4 | 3 |
| 0x10c | 3 | 0x104 | 2 |
| 0x104, 0x108 | 2 | pc + 4 | 2 |
| 0x10c | 2 | 0x104 | 1 |
| 0x104, 0x108 | 1 | pc + 4 | 1 |
| 0x10c | 1 | 0x110 | 0 |

## Rule 3: a count of 0

A loop whose count is 0 is inactive (HWLP 50 and 134). Its body runs once, as straight-line code: a
count of 0 does not skip it. Counts 0 and 1 therefore execute the same instructions.

A loop is active as soon as its count is not 0, so the count is written last (HWLP 134).

## Rule 4: traps

An instruction that takes an exception, or in front of which an interrupt is taken, does not retire.
So rule 2 does not apply to it: both counts keep their values, and `mepc` is its pc, also when it is
the last one of a body. After an `mret` to it, rule 2 applies when it retires (HWLP 169-170).

An interrupt between the last body instruction and the next one has the next pc of rule 2 in `mepc`.

A trap does not save or clear the loop registers. A handler that uses hardware loops saves and
restores them (HWLP 191-193). It reads them with `csrr` and writes them with `cv.start`, `cv.end` and,
last, `cv.count`.

## Rule 5: a handler that skips the instruction

If a handler returns behind the trapping instruction instead of to it, that instruction never retires
and rule 2 is never applied. At the last body instruction, `mepc + 4` would leave the loop early. The
handler then does the work of rule 2 itself. The first line that holds applies (HWLP 154-160):

| | Condition | `mepc` | Count |
|---|---|---|---|
| 1 | `mepc` = `lpend0 - 4` and `lpcount0` > 1 | `lpstart0` | `lpcount0` - 1 |
| 2 | `mepc` = `lpend0 - 4` and `lpcount0` = 1 | `mepc + 4` | `lpcount0` - 1 |
| 3 | `mepc` = `lpend1 - 4` and `lpcount1` > 1 | `lpstart1` | `lpcount1` - 1 |
| 4 | `mepc` = `lpend1 - 4` and `lpcount1` = 1 | `mepc + 4` | `lpcount1` - 1 |
| 5 | `lpstart0` <= `mepc` < `lpend0 - 4`, or `lpstart1` <= `mepc` < `lpend1 - 4` | `mepc + 4` | none |

If no line holds, the instruction does not end an iteration, and the handler adds 4 to `mepc` as usual.

CV32E40P gives these rules for `ecall` and `ebreak`, and says that a handler of illegal instructions
that resumes may need the same (HWLP 172-175). On MyCPU they hold for every exception.

Project software never places `ecall` or `ebreak` last in a body.

## Rule 6: constraints

A violated constraint is a program error. It raises no exception (HWLP 45). The golden model stops
with a message that names the rule and the pc (HWLP 47-50). What the RTL does is unspecified.

The constraints are checked for each instruction with `lpstart[L] <= pc <= lpend[L] - 4` while
`lpcount[L]` is not 0, before it executes. Below, "the body" is this range.

| HWLP | Constraint | What the golden model reports |
|---|---|---|
| 54 | PC-relative setup instructions are aligned | nothing: every pc is a multiple of 4 on MyCPU |
| 56 | start and end are aligned | nothing: bits 1 and 0 are always 0 |
| 58 | the end is greater than the start | `lpend[L] <= lpstart[L]`; see below |
| 60 | start and end do not change while the count is not 0 | `cv.start`, `cv.end`, `cv.setup` or an immediate form of them, of loop L, in the body |
| 62 | the end points behind the last body instruction | nothing: this defines the end |
| 64 | at least 3 instructions | `lpend[L] - lpstart[L]` < 12 |
| 66-68 | nested loops: the outer end is at least 8 bytes behind the inner one | the pc is in both bodies and `lpend[1] < lpend[0] + 8` |
| 73 | a loop is entered at its start | pc is not `lpstart[L]`, and the instruction before it was neither in the body, with the loop already active, nor an `mret` |
| 75 | the registers of a loop do not change in its own body | `cv.count` or `cv.counti` of loop L in the body (the others are reported by 60) |
| 77 | no compressed instruction | nothing: MyCPU has none, and such a word traps as illegal |
| 79 | no jump or branch | `jal`, `jalr` or a branch in the body, taken or not |
| 81 | no memory ordering | `fence` or `fence.i` in the body |
| 83 | no `mret`, `dret` or `wfi` | `mret` or `wfi` in the body; `dret` traps as illegal on MyCPU |

* `ecall` and `ebreak` are allowed in a body (HWLP 83). An illegal instruction there, a `csrw` to
  `0xCC0` included, is not a violation: it traps and changes no loop register.
* The exception for `mret` in line 73 is the return from a trap to the middle of a body (rule 4).

**What this check does not see.** It looks only at instructions in a body, as HWLP 50 suggests.

* Line 58: if the end is not greater than the start, the range is normally empty, and no instruction
  is checked. Only an end of 0 is found, since `lpend[L] - 4` then wraps to 0xfffffffc. This is the
  case of a count written without an end.
* Line 60: a start or end that changes outside the body while the count is not 0 is not found.

`scripts/hwlp/check-elf.py` finds the first case in the linked file, if the addresses are not taken
from a register. Nothing in the project finds the second.

## The program for the mutant `stale-reload`

`stale-reload` does not give back the speculative decrements of the requests and words that a branch or
jump drops. The program that must fail is **`hwlp-setup`**, run with `I_WAIT=2`.

It has a taken `jal` between a long-form setup and its body. The loop is already active, and the fetch
unit runs on behind the `jal` into the body. If it requests the word at `lpend - 4` before the `jal`
redirects it, the speculative count falls for an iteration that never happens. For this the `jal`
stands close to a body of 3 instructions.

The commit check repairs the wrong path that follows, so the output of the program can still be right.
The failure to expect is the simulation assertion that compares the speculative counts with the
architectural ones. The mutant does not exist yet, and Section 4 of the project must confirm this.
