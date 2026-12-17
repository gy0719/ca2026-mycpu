# T5 Q1 measurement: the price of the bus

The prediction in `notes/t5-q1.md` was committed and pushed first, at commit `c4b64fa`. The
runs below came after the push (`git status` showed `main...origin/main` with `c4b64fa` on the
remote before the first run).

Commits (`git log --format='%h %ad %s' -- notes/`):

```text
<this commit>  Measure the price of the bus for T5 Q1
c4b64fa Thu Dec 17 21:23:44 2026 +0800 Predict the price of the bus for T5 Q1
```

## Commands

```bash
cd ~/ca2026-mycpu/5-soc
make bench-one VARIANT=EarlyBranch BENCH_OUT=../build/q1-earlybranch.csv
make bench-one VARIANT=Forward BENCH_OUT=../build/q1-forward.csv
```

The `qrcode-table-M` rows:

```text
task,variant,arch,benchmark,cycles,instret,cpi,score,score_unit,run_cycles,run_instret,run_cpi,exit,hpm_cycles,hpm_instret,hpm1,hpm2,hpm3,hpm4,hpm5,hpm6,hpm7,hpm8
T5,EarlyBranch,rv32im_zicsr,qrcode-table-M,1130118,637716,1.772,-,-,5758403,3217163,1.790,0,1130140,637732,92548,83770,0,106402,75975,83770,133679,34
T5,Forward,rv32im_zicsr,qrcode-table-M,1158504,637716,1.817,-,-,5920339,3217141,1.840,0,1158528,637732,92548,83770,0,43225,167540,83770,133679,34
```

## Prediction and measurement

### `EarlyBranch` (my variant)

| `qrcode-table-M` | T4 | predicted | measured | measured - predicted |
|---|---:|---:|---:|---:|
| cycles (program's line) | 920466 | 1130120 | **1130118** | **-2** |
| instret | 637716 | 637716 | **637716** | 0 |
| CPI | 1.443 | 1.772 | **1.772** | 0 |
| hpm_cycles | 920487 | 1130141 | **1130140** | **-1** |
| hpm_instret | 637732 | 637732 | **637732** | 0 |
| hpm1 divider busy | 92548 | 92548 | **92548** | 0 |
| hpm2 taken branch or jump | 83770 | 83770 | **83770** | 0 |
| hpm4 load-use stall | 106402 | 106402 | **106402** | 0 |
| hpm5 flush bubble | 83770 | 75975 | **75975** | 0 |
| hpm6 I-side wait | 0 | 83770 | **83770** | 0 |
| hpm7 D-side wait | 0 | 133679 | **133679** | 0 |
| hpm8 other | 35 | 35 | **34** | **-1** |

Check of the partition: 637732 + 92548 + 106402 + 75975 + 83770 + 133679 + 34 = 1130140.

### `Forward` (the other variant)

| `qrcode-table-M` | T4 | predicted | measured | measured - predicted |
|---|---:|---:|---:|---:|
| cycles (program's line) | 941057 | 1158506 | **1158504** | **-2** |
| instret | 637716 | 637716 | **637716** | 0 |
| CPI | 1.476 | 1.817 | **1.817** | 0 |
| hpm_cycles | 941079 | 1158528 | **1158528** | 0 |
| hpm_instret | 637732 | 637732 | **637732** | 0 |
| hpm1 divider busy | 92548 | 92548 | **92548** | 0 |
| hpm2 taken branch or jump | 83770 | 83770 | **83770** | 0 |
| hpm4 load-use stall | 43225 | 43225 | **43225** | 0 |
| hpm5 flush bubble | 167540 | 167540 | **167540** | 0 |
| hpm6 I-side wait | 0 | 83770 | **83770** | 0 |
| hpm7 D-side wait | 0 | 133679 | **133679** | 0 |
| hpm8 other | 34 | 34 | **34** | 0 |

Check of the partition: 637732 + 92548 + 43225 + 167540 + 83770 + 133679 + 34 = 1158528.

### What the bus costs, per instruction (hpm region, 637732 instructions)

| event | `EarlyBranch` cycles | per instruction | `Forward` cycles | per instruction |
|---|---:|---:|---:|---:|
| hpm7 D-side wait (1 per load or store) | +133679 | +0.210 | +133679 | +0.210 |
| hpm6 I-side wait (1 per redirect) | +83770 | +0.131 | +83770 | +0.131 |
| hpm5 flush bubble | -7795 | -0.012 | 0 | 0 |
| hpm8 other | -1 | 0.000 | 0 | 0 |
| total | **+209653** | **+0.329** | **+217449** | **+0.341** |

**The CPI of `qrcode-table-M` goes from 1.443 to 1.772 on `EarlyBranch` and from 1.476 to 1.817 on
`Forward`.** Two thirds of the price is the data side, because loads and stores (133679) are more
frequent than redirects (83770) in this program.

## Each event against the prediction

- **hpm7 = 133679 = 98639 loads + 35040 stores, exactly.** Each RAM access waits one cycle in MEM
  for R or B, and a D-side wait is first in the partition.
- **hpm6 = 83770 = hpm2, exactly, on both variants.** Each redirect's refetch is answered one
  cycle after its AR instead of in the same cycle.
- **hpm5 = 75975 on `EarlyBranch` (-7795), 167540 on `Forward` (unchanged), exactly.** The 7795
  flush bubbles that disappear are those of the branches and jumps that come right after a store
  (7279) or after a load that they do not read (516). That access waits in MEM in the cycle after
  the redirect, so EX holds the branch and the flush bubble from ID never enters it.
- **hpm1, hpm4, instret, hpm2: unchanged, exactly.**
- **The model was exact on every event it simulates.** The model gave +209654 on `EarlyBranch` and
  +217449 on `Forward`, and the core gave +209653 and +217449.

## The differences

There are three, all of 1 or 2 cycles, and all at the edges of the measured region: in the
`read_cycle` / `read_instret` code around the region's markers, which the model does not simulate
(it leaves out "other"). I located them by comparing the retire logs of T4 and T5
(`+retire-log`) instruction by instruction around the start and stop markers of region M: the
`idle <n>` lines give the empty commit cycles before each instruction.

```text
                                                  idle before the instruction
                                                   T4 EB  T5 EB | T4 Fwd T5 Fwd
start  80002d44 ret (return from the start marker)     2     2  |    2      2
       800000d8 rdcycleh                               2     2  |    2      3   <- (a), (b)
       800000dc rdcycle   (the program's first read)   2     2  |    2      2
stop   80001354 ret (from the measured function)       0     0  |    0      0
       80000110 mv s5, a0                              1     2  |    2      3   (inside the program's region)
       ...      rdinstreth, rdinstret, ...
       80000128 rdcycle   (the program's last read)    2     2  |    2      2
       80000134 jal (to the stop marker)               0     0  |    0      0
       80002c1c li a5, 0x7fd                           1     2  |    2      3   <- (c)
```

### (a) `EarlyBranch`: hpm8 = 34 instead of 35 (-1), so hpm_cycles -1

`rdcycleh` is the target of the `ret` that leaves the start marker, and it is a CSR read, which
waits in ID until everything older has committed.

- On T4, the `ret` redirects from ID; ID gets `rdcycleh` 2 cycles later (1 flush bubble), and
  `rdcycleh` then waits 1 cycle for the `ret` to commit: 1 flush + **1 "other"**.
- On T5, `rdcycleh` arrives one cycle later (1 flush + **1 I-side wait**). By then the `ret` has
  committed, so no serialization wait is left.

The I-side wait that I predicted for this redirect took the place of an "other" cycle instead of
adding one. The 2 idle cycles are the same on both, so hpm6 is +1 as predicted, hpm8 is -1, and
the total is 1 below the prediction. This is the effect that T4 Q1 measured (4 "other" cycles
hidden behind I-side waits there), here only once, because the region has only one such
redirect.

On `Forward`, the `ret` redirects from EX, and the 2 flush bubbles already cover the
serialization wait on T4 (2 idle, all flush). On T5 the I-side wait comes after them (3 idle):
+1, as predicted, and hpm8 stays 34.

### (b), (c) The program's `cycles`: -2 on both variants

My prediction assumed that the program's own count (the `perf: ecc=M` line, `rdcycle` at
`800000dc` to `rdcycle` at `80000128`) grows by as much as the hpm region (between the markers).
It does not: the hpm region includes a few instructions on each side that the program's count
does not. Redirects there cost the extra I-side wait in hpm_cycles only:

| extra cycle on T5, between a marker and the program's `rdcycle` | `EarlyBranch` | `Forward` |
|---|---:|---:|
| (b) the `ret` from the start marker, before the first `rdcycle` | 0 (hidden, see (a)) | +1 |
| (c) the `jal` to the stop marker, after the last `rdcycle` | +1 | +1 |
| total outside the program's count | **1** | **2** |

So the program's change is the hpm change minus these:

```text
EarlyBranch: 209653 - 1 = 209652   (measured 1130118 - 920466 = 209652)
Forward:     217449 - 2 = 217447   (measured 1158504 - 941057 = 217447)
```

Against the prediction (which had +209654 and +217449 for the program too): -2 on both, for two
different reasons on `EarlyBranch` ((a) and (c)) and for (b) and (c) on `Forward`. The change in
the gap between the two counts confirms it: hpm_cycles - cycles is 21 -> 22 on `EarlyBranch` and
22 -> 24 on `Forward`.

## Conclusion

The bus costs this core exactly what `I_WAIT=1 D_WAIT=1` costs on T4: **one cycle per load or
store and one per redirect**. On `EarlyBranch` it costs 7795 cycles less, because a store right
before a branch hides the branch's flush bubble. The crossbar adds no cycle, the master starts
each request in the cycle the core presents it, and straight-line fetch keeps its rate of one
word per cycle. The only cycles that the model could not give are 1 or 2 at the markers, where
a serialization wait and an I-side wait share the same cycles.
