# T4 Q3 measurement: serialization

The prediction is `notes/t4-q3.md` (commit `decb798`, pushed before these runs). Default
parameters (`I_WAIT=0`, `D_WAIT=0`).

Commits (`git log --format='%h %ad %s' -- notes/`):

```text
a393e9e Wed Dec 16 16:20:05 2026 +0800 Measure the serialization of T4 Q3
decb798 Wed Dec 16 15:41:56 2026 +0800 Predict the serialization of T4 Q3
```

## Runs

```bash
cd 4-pipeline
for v in Stall Forward EarlyBranch; do
  make sim VARIANT=$v ELF=../build/sw/mycpu/rv32im_zicsr/csrloop.elf \
    SIM_ARGS="+retire-log=../build/q3-$v.log"
done
```

Each run prints `csrloop: 100 reads of mhpmcounter3, counted` and exits 0:

| | `Stall` | `Forward` | `EarlyBranch` |
|---|---:|---:|---:|
| whole program: cycles | 3333 | 2926 | 2680 |
| whole program: instret | 1747 | 1747 | 1747 |

## The retire log: one iteration in steady state

The third iteration, cut after the `val=` field (`val` of the `csrr` is the counter it read, `val`
of the `sub` the difference from the previous read):

```text
Forward (Stall is the same)                         EarlyBranch
pc=80000080 bnez t3,loop                            pc=80000080 bnez t3,loop
idle 2                                              idle 1
pc=80000068 addi t3,t3,-1        val=00000061       pc=80000068 addi t3,t3,-1        val=00000061
idle 2                                              idle 2
pc=8000006c csrr a1,mhpmcounter3 val=0000000c       pc=8000006c csrr a1,mhpmcounter3 val=0000000c
idle 2                                              idle 2
pc=80000070 sub  t4,a1,t6        val=00000004       pc=80000070 sub  t4,a1,t6        val=00000004
pc=80000074 mv   t6,a1           val=0000000c       pc=80000074 mv   t6,a1           val=0000000c
pc=80000078 nop                                     pc=80000078 nop
pc=8000007c add  t5,t5,t4        val=0000000c       pc=8000007c add  t5,t5,t4        val=0000000c
pc=80000080 bnez t3,loop                            pc=80000080 bnez t3,loop
idle 2                                              idle 1
```

## Over the whole loop

The idle cycles in front of each record of the loop, over the 100 iterations, and the values that
the `csrr` read:

| | `Stall` | `Forward` | `EarlyBranch` |
|---|---|---|---|
| idle before `addi` (flush) | 99 × 2, 1 × 0 | 99 × 2, 1 × 0 | 99 × 1, 1 × 0 |
| idle before `csrr` (waits for the `addi` to commit) | 100 × 2 | 100 × 2 | 100 × 2 |
| idle before `sub` (waits for the `csrr` to commit) | 100 × 2 | 100 × 2 | 100 × 2 |
| idle before `mv`, `nop`, `add`, `bnez` | 0 | 0 | 0 |
| difference of consecutive reads of `mhpmcounter3` | 99 × 4 | 99 × 4 | 99 × 4 |
| first read | 4 | 4 | 4 |
| cycles from the first `addi` to the last `bnez`, both included | 1298 | 1298 | 1199 |

## Prediction and measurement

| | predicted `Stall` / `Forward` / `EarlyBranch` | measured |
|---|---|---|
| cycles of one steady iteration | 13 / 13 / 12 | **13 / 13 / 12** |
| CPI of the loop in steady state | 1.857 / 1.857 / 1.714 | **1.857 / 1.857 / 1.714** |
| "other" cycles per `csrr` (the read difference) | 4 / 4 / 4 | **4 / 4 / 4** |
| flush bubbles per taken `bnez` | 2 / 2 / 1 | **2 / 2 / 1** |
| cycles of the loop | 1298 / 1298 / 1199 | **1298 / 1298 / 1199** |
| CPI of the loop (700 instructions) | 1.854 / 1.854 / 1.713 | **1.854 / 1.854 / 1.713** |

Every number is as predicted.

The first read, 4, was not part of the prediction, but it follows from the same rule:
`csrw mhpmcounter3, zero` zeroes the counter when it commits. Then:

- The `li t3` behind it waits 2 cycles (the `csrw` serializes too).
- The first `csrr` waits 2 cycles for the `addi`.

That is 2 + 2 = 4 "other" cycles before the first read.

## The "other" cycles of a `csrr`

Each iteration has 6 cycles (`Stall`, `Forward`) or 5 (`EarlyBranch`) in which nothing retires.
The counter counts only event "other", and it grows by exactly 4 per iteration. So:

- The 4 cycles around the `csrr` are all "other": 2 in which the `csrr` waits in ID for the
  `addi` (in EX, then in MEM) to commit, and 2 in which the `sub` waits in ID for the `csrr` (in
  EX, then in MEM) to commit.
- The remaining 2 (or 1) are the flush bubbles of the `bnez`, which the counter does not count.
- None of them is a load-use stall.

## The younger instruction that reads the result

The `sub` reads `a1` at distance 1, and in every iteration it gets the right difference (4). It
waits for the `csrr` to commit, and it waits for exactly the 2 cycles that any instruction behind a
`csrr` waits. It does not wait for the data:

- When the `sub` leaves ID, the `csrr` is in WB. Its value comes from MEM/WB, or on `Stall` it is
  written through to ID.
- The hazard unit also sees a dependency on a value that is produced in MEM, the same as a load's.
  But the cycles it would stall are already serialization cycles. They are counted as "other",
  which the read difference of 4 confirms, and the data adds no cycle of its own.
- So there are 2 idle cycles before the `sub` on `Forward`, where a real load-use would cost 1.
  Those 2 are the serialization of the `csrr`, not a load-use stall.
