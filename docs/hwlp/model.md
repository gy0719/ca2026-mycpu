<!-- SPDX-License-Identifier: MIT -->
# Timing model of the hardware loops

This is the model behind `results/hwlp/prediction.csv`. It was written before any hardware loop
exists in T4. `scripts/hwlp/predict.py` applies it to the retire logs of the unmodified core, and
`scripts/hwlp/predict.sh` produces the whole prediction.

All numbers hold for `I_WAIT=0 D_WAIT=0 DIV_LATENCY=34 TICK_DIVISOR=1`, so events 6 and 7 are 0.
"README" below is `4-pipeline/README.md`.

## Re-timing a list of instructions

Each instruction leaves ID in a cycle `leave`, is in EX one cycle later, and commits in MEM at
`commit = leave + 2`. One instruction leaves ID per cycle unless a rule below holds it. A cycle in
which ID sends nothing becomes a bubble, which is counted when it reaches MEM (README 175-178).

| # | Rule | Event | Source |
|---|------|-------|--------|
| 1 | `Stall`: the consumer leaves ID after the producer's commit | 4 | README 91-98 |
| 2 | `Forward`, `EarlyBranch`: a consumer of a load or CSR value leaves ID no earlier than the producer's commit; other results cost nothing | 4 | README 91-98 |
| 3 | `EarlyBranch`: a branch or `jalr` leaves ID no earlier than the producer's commit, and one cycle later still behind a load or CSR read | 4 | README 98, 100-106 |
| 4 | a result for `x0` is never waited for | | README 128 |
| 5 | a taken branch or jump is followed by 2 bubbles, with `EarlyBranch` by 1; a branch that is not taken costs nothing | 5 | README 153-155 |
| 6 | CSR instructions, `mret`, `wfi` and `fence.i` wait in ID until EX and MEM are empty, and the next instruction waits until they have committed | 8 | README 83-85 |
| 7 | a division holds EX for 34 more cycles, or 1 for a division by zero or the signed overflow | 1 | README 175-176, `docs/hpm-events.md` |
| 8 | if several rules hold ID in the same cycle, the first of this list counts it: flush, serialization, data hazard | | `docs/hpm-events.md`, `CPU.scala` (`id_bubble`) |

Event 2 counts the taken branches and all jumps. A region begins behind the CSR write that enables
the counters and ends with the one that stops them, which is counted.

**Check.** With the transform `identity`, the model gives every count (instructions, cycles, events
1, 2, 4, 5 and 8) of the unmodified core exactly: in the 18 regions of `hwlp-kern-plain`, and in the
12 regions of Dhrystone, DureMark and the QR encoder. The QR encoder covers the 34 cycles of rule 7.
No region divides by zero or overflows, so the 1-cycle case is not checked; no kernel divides at all.

## The transform `hwlp`

The transform changes the list of instructions and then applies the same rules.

1. The removable instructions, the `addi` and the `bnez` of every iteration, are removed, and with the
   branch its flush bubbles.
2. One setup instruction (`cv.setup`) is inserted per entry, in front of the body. It reads the count
   from the register that the plain form counts with, so the `li` of that register stays.
3. The instruction behind the last one of the body is the first one of the body, or on the last
   iteration the one behind the loop. Both follow without a bubble, so a hazard between the end and
   the start of the body, which the two removed instructions hid, now stalls by rules 1 to 3.

The setup instruction follows the policy that the project fixes: it is serialized like a CSR
instruction, and at commit it redirects the fetch unit to pc + 4.

| Cycle | setup instruction | next instruction | In MEM |
|---|---|---|---|
| 0 | waits in ID | | the instruction before it |
| 1 | leaves ID | | bubble (event 8) |
| 2 | EX | | bubble (event 8) |
| 3 | commits in MEM, redirects | | the setup instruction |
| 4 | | fetched again | bubble (event 5) |
| 5 | | ID | bubble (event 5) |
| 6 | | EX | bubble (event 5) |
| 7 | | commits in MEM | the next instruction |

The three bubbles behind it are flush bubbles, as behind an `mret`, which redirects from MEM in the
same way. So a setup instruction costs `P = 2 + 3 = 5` cycles besides its own, on every variant. This
is a constant in the kernels, because the instruction in front of a setup is always the `li` of its
count.

What the RTL must provide for the prediction to hold: the redirect of the setup instruction counts
as event 5, a loop jump costs no bubble and is not event 2, and the fetch unit never runs empty
behind a loop jump.

## Closed form

    delta = R N + F T + S - U E - P U E

| Term | Meaning | Value here |
|---|---|---|
| N, T, E | iterations, taken backward branches, entries | see the table |
| R | removable instructions per iteration | 2 |
| F | flush bubbles per taken branch | 2, 2, 1 (`Stall`, `Forward`, `EarlyBranch`) |
| S | stall cycles that disappear minus those that appear | see below |
| U | setup instructions per entry | 1 |
| P | serialization and redirect cycles per setup instruction | 5 |

S comes from the hazard table:

* The `bnez` behind its `addi` stalls 2 cycles on `Stall` and 1 on `EarlyBranch`. Both disappear, N
  times.
* All other changes are on `Stall` only, since they need a result that no other variant waits for:

| Kernel, loop | Stall cycles that appear | Stall cycles that disappear |
|---|---|---|
| dot 0, fir 0, matmul 0 | exit: `add t2` then `sw t2`, 2 per entry | |
| fir 1, matmul 1 | jump back: `addi a1` (`a5`), `mv a3`, `mv a4` from `a1` (`a5`), 1 per jump | |
| crc 0 | jump back: `xor t2` then `andi t0, t2`, 2 per jump | entry: `xor t2`, `li t6`, `andi t0, t2`, 1 per entry; the setup instruction now stands between them |
| crc 1 | jump back: `lbu t1`, `addi a1`, `xor` with `t1`, 1 per jump | entry: `lbu t1`, `li t5`, `xor` with `t1`, 1; likewise |
| short 0 | jump back: `addi t2` then `addi t2`, 2 per jump | |

Each cell is S / delta:

| Loop | N | T | E | Stall | Forward | EarlyBranch | CV32E40P |
|---|---|---|---|---|---|---|---|
| copy 0 | 256 | 255 | 1 | 512 / 1528 | 0 / 1016 | 256 / 1017 | 0 / 1021 |
| dot 0 | 256 | 255 | 1 | 510 / 1526 | 0 / 1016 | 256 / 1017 | 0 / 1021 |
| fir 0 | 4096 | 3840 | 256 | 7680 / 22016 | 0 / 14336 | 4096 / 14592 | 0 / 15616 |
| fir 1 | 256 | 255 | 1 | 257 / 1273 | 0 / 1016 | 256 / 1017 | 0 / 1021 |
| matmul 0 | 4096 | 3840 | 256 | 7680 / 22016 | 0 / 14336 | 4096 / 14592 | 0 / 15616 |
| matmul 1 | 256 | 240 | 16 | 272 / 1168 | 0 / 896 | 256 / 912 | 0 / 976 |
| crc 0 | 2048 | 1792 | 256 | 768 / 6912 | 0 / 6144 | 2048 / 6400 | 0 / 7424 |
| crc 1 | 256 | 255 | 1 | 258 / 1274 | 0 / 1016 | 256 / 1017 | 0 / 1021 |
| short 0 | 256 | 192 | 64 | 128 / 640 | 0 / 512 | 256 / 576 | 0 / 832 |

`scripts/hwlp/closed-form.py` holds these terms, derived by hand, and checks that their sum equals
`predict.py` for every kernel. It does not use the re-timing.

## Worked example: `short`

The body is three dependent `addi` on `t2`. The loop runs 4 iterations and is entered 64 times from
a software loop, so N = 256, T = 64 x 3 = 192 and E = 64.

One iteration that jumps back, in cycles:

| | Stall | Forward | EarlyBranch |
|---|---|---|---|
| plain: 5 instructions | 5 | 5 | 5 |
| plain: stalls inside the body | 4 | 0 | 0 |
| plain: `addi t6` then `bnez t6` | 2 | 0 | 1 |
| plain: flush bubbles | 2 | 2 | 1 |
| **plain** | **13** | **7** | **7** |
| hardware loop: 3 instructions | 3 | 3 | 3 |
| hardware loop: stalls inside the body | 4 | 0 | 0 |
| hardware loop: last `addi` then first `addi` | 2 | 0 | 0 |
| **hardware loop** | **9** | **3** | **3** |

The whole kernel:

| Term | Stall | Forward | EarlyBranch |
|---|---|---|---|
| R N = 2 x 256 | 512 | 512 | 512 |
| F T | 2 x 192 = 384 | 2 x 192 = 384 | 1 x 192 = 192 |
| S | 2 x 256 - 2 x 192 = 128 | 0 | 1 x 256 = 256 |
| - U E | -64 | -64 | -64 |
| - P U E = - 5 x 64 | -320 | -320 | -320 |
| **delta** | **640** | **512** | **576** |
| plain cycles | 3670 | 2006 | 2067 |
| **predicted cycles** | **3030** | **1494** | **1491** |

## CV32E40P (analytic)

These rows are marked `analytic`. They come from the manual and the source of `cv32e40p_v1.8.3`, not
from a run or from a model that was checked against a run.

| Quantity | Value | Source |
|---|---|---|
| ALU instruction, `mul`, aligned load or store | 1 cycle | `pipeline.rst` 94-108 |
| taken branch, branch not taken, jump | 3, 1, 2 cycles, so F = 2 | `pipeline.rst` 118-130 |
| use of a loaded value by the next instruction | 1 stall | `pipeline.rst` 67 |
| `jalr` on the result of the instruction before it | 1 stall | `pipeline.rst` 68 |
| other dependences | 0, so S = 0 in every kernel | `pipeline.rst` 61 |
| loop jump | 0 | `corev_hw_loop.rst` 27-28 |
| setup instruction | 1 cycle, so P = 0 | `cv32e40p_id_stage.sv` 1355-1380: the loop registers are written from ID; the manual gives no number |

The platform code of this core does not exist yet, and Section 6 subtracts an empty marker pair from
every region. So the counts of these rows run from the return of `bench_mark_start` to the call of
`bench_mark_stop`, both excluded, and only the instructions and the cycles are predicted.

## Loops of the benchmarks

`prediction.csv` has one row per loop of `results/hwlp/eligible.csv`. The loops of a region are
converted one after another, inner loops first, and `delta` is what each conversion saves after the
ones before it. Their sum is therefore what converting all of them saves. Assumptions:

* The trip count is in a register when the loop is entered (`cv.setup`), so U = 1. Code that a
  compiler might need to compute it is not charged.
* Only the instructions that the profile proved removable are removed.
* A setup instruction that a taken branch or jump leads to waits less than 2 cycles for EX and MEM,
  since the bubbles of that transfer already empty them. `predict.py` times this exactly, so these
  rows are not computed with a constant P.

The sums are upper bounds for a compiler that converts every eligible loop:

| Workload | Stall | Forward | EarlyBranch |
|---|---|---|---|
| Dhrystone | 0 | 0 | 0 |
| DureMark | 70980 (1.046x) | 74600 (1.063x) | 45700 (1.039x) |
| QR table L | 21311 (1.017x) | 21012 (1.023x) | 13465 (1.015x) |
| QR table H | 34447 (1.017x) | 34013 (1.023x) | 22020 (1.015x) |

* One loop has a negative `delta`: 80001020 in QR table L runs one iteration per entry, so its setup
  costs more than the branch that it replaces.
* **Nested loops.** CV32E40P wants the end of an outer loop at least 8 bytes behind the end of the
  inner one (`corev_hw_loop.rst` 66-68). The eligibility rules do not check this. Four of the six
  nests of DureMark would need one `nop` per outer iteration. `nop_cost` gives its price, 780 cycles
  in total on `Stall` and 800 on the other two. It is not subtracted from `delta` or from the sums
  above; the DureMark speedup on `Forward` would fall from 1.063x to 1.062x.
