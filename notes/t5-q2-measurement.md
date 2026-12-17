# T5 Q2 measurement: wait states

The prediction in `notes/t5-q2.md` was committed and pushed first, at commit `a98a4b7`. The gate
of `make` let the run start only then:

```text
  PREDICT T5.Q2: notes/t5-q2.md at a98a4b75f6, pushed
```

Commits (`git log --format='%h %ad %s' -- notes/`):

```text
<this commit>  Measure the wait states of T5 Q2
a98a4b7 Thu Dec 17 21:45:34 2026 +0800 Predict the wait states of T5 Q2
```

## Commands

```bash
cd ~/ca2026-mycpu/5-soc
make bench-one RAM_WAIT=1 VARIANT=Forward BENCH_OUT=../build/q2.csv
```

The `qrcode-table-L` row of `../build/q2.csv`:

```text
task,variant,arch,benchmark,cycles,instret,cpi,score,score_unit,run_cycles,run_instret,run_cpi,exit,hpm_cycles,hpm_instret,hpm1,hpm2,hpm3,hpm4,hpm5,hpm6,hpm7,hpm8
T5,Forward+w1,rv32im_zicsr,qrcode-table-L,1725117,630122,2.738,-,-,8874511,3217185,2.758,0,1725144,630138,92174,83410,0,43334,166820,532483,260164,31
```

The waveform (the model that `make` built for `RAM_WAIT=1`, `build/t5-forward-w1/`):

```bash
cd ~/ca2026-mycpu
build/t5-forward-w1/Vsim +elf=build/sw/mycpu/rv32im_zicsr/qrcode.elf \
    +trace=build/q2/q2.fst +trace-start=18150 +max-cycles=18300
gtkwave build/q2/q2.fst build/q2/q2.gtkw
```

Cycle 18150 is a little before the start marker of region L (the marker commits near cycle
18174). `+max-cycles` stops the run after 150 cycles.

## Prediction and measurement

| `qrcode-table-L`, `Forward` | `RAM_WAIT=0` | predicted | measured | measured - predicted |
|---|---:|---:|---:|---:|
| cycles (program's line) | 1145968 | 1725137 | **1725117** | **-20** |
| instret | 630122 | 630122 | **630122** | 0 |
| CPI | 1.819 | 2.738 | **2.738** | **0** |
| hpm_cycles | 1145992 | 1725161 | **1725144** | **-17** |
| hpm_instret | 630138 | 630138 | **630138** | 0 |
| hpm1 divider busy | 92174 | 92174 | **92174** | 0 |
| hpm2 taken branch or jump | 83410 | 83410 | **83410** | 0 |
| hpm4 load-use stall | 43334 | 43330 | **43334** | **+4** |
| hpm5 flush bubble | 166820 | 166820 | **166820** | 0 |
| hpm6 I-side wait | 83410 | 532501 | **532483** | **-18** |
| hpm7 D-side wait | 130082 | 260164 | **260164** | 0 |
| hpm8 other | 34 | 34 | **31** | **-3** |

Check of the partition: 630138 + 92174 + 43334 + 166820 + 532483 + 260164 + 31 = 1725144.

**The CPI goes from 1.819 to 2.738 (+0.919), as predicted.** Per instruction (630138 in the
region):

| event | change | per instruction |
|---|---:|---:|
| hpm6 I-side wait | +449073 | +0.713 |
| hpm7 D-side wait | +130082 | +0.206 |
| hpm8 other | -3 | 0.000 |
| total | +579152 | +0.919 |

**Three quarters of the price is on the fetch side**, although a fetch and a load get the same
wait state. Each load or store pays its extra cycle once, but every fetch of the program pays
one, and the instruction master cannot overlap them.

## Each event against the prediction

- **hpm7 = 260164 = 2 x (96262 loads + 33820 stores), exactly.** Each RAM access now waits 2
  cycles in MEM (the waveform below shows one).
- **hpm6 = 532483, 18 below the predicted 532501.** The model counts 823248 fetches: 2 cycles each
  at the instruction master, plus 75909 cycles in which the master idles, is about the whole
  region. The 18 cycles are at the markers (below).
- **hpm5 = 166820 (unchanged), hpm1 = 92174 (unchanged), exactly.**
- **hpm4 = 43334: unchanged, not -4.** The -4 I predicted was not a change of the core. The model
  counts 4 load-use cycles more than the core near the markers with `RAM_WAIT=0` (43338 against
  43334), and these 4 vanish in the model with the slow fetch. I took the model's change, so I
  carried its own error at the markers into the prediction.
- **hpm8 = 31 (-3)**: see below.

## The differences: the serialization of the counter reads hides the slow fetch

The model does not simulate "other": it lets a CSR read commit as soon as its operands allow. I
compared the core's retire logs with `RAM_WAIT=0` and `RAM_WAIT=1` instruction by instruction
against the model's commit cycles with `(1, 1)` and `(2, 2)` (`idle <n>` lines, region L). The
change of the empty cycles before each instruction is the same in the core and in the model for
every instruction of the region, **except 16, all in `read_cycle` and `read_instret` at the two
ends**:

```text
  instruction                     core idle (w0 -> w1)    model idle ((1,1) -> (2,2))
  800000dc rdcycle                      2 -> 2                   0 -> 1
  800000e0 rdcycleh                     2 -> 2                   0 -> 1
  800000e8 rdinstreth                   2 -> 2                   0 -> 1
  ...      (14 CSR reads and branches of the four calls, and the jal and li around them)
  80002c20 csrw mcountinhibit (stop)    2 -> 2                   0 -> 1
```

A CSR read waits in ID until everything older has committed: 2 cycles of "other" on both. With
`RAM_WAIT=1` the fetch of the next word also takes 2 cycles, and the core does it **during** the
serialization wait. So the slow fetch costs nothing there. The model, which has no
serialization, charges each of these instructions one I-side wait instead. In the counters, these predicted
I-side waits are not there (hpm6 -18). The core also counts 3 "other" cycles fewer (hpm8 -3);
I have not located those 3, but they must sit in the same instructions, since nothing else
differs, and a serialization wait that becomes an I-side wait is what Q1 (a) found. Net: -17 =
-16 at these instructions and 1 more that my comparison cannot see (it starts one instruction
after the start marker, at the marker's own `ret`).

### The program's `cycles`: -20 = -17 and 3 outside its count

As in Q1, the hpm region contains a few instructions on each side that the program's own
`rdcycle` pair does not. Two of them are the targets of redirects, and with `RAM_WAIT=1` they
wait longer:

| instruction (between a marker and the program's `rdcycle`) | core idle `RAM_WAIT=0` | `RAM_WAIT=1` |
|---|---:|---:|
| `800000d8 rdcycleh`, target of the `ret` from the start marker | 3 | 5 (+2) |
| `80002c1c li a5, 0x7fd`, target of the `jal` to the stop marker | 3 | 4 (+1) |

```text
program's change = hpm change - 3 = 579152 - 3 = 579149   (measured 1725117 - 1145968 = 579149)
```

## The waveform: one fetch and one load

From `build/q2/q2.fst`. Rows are clock cycles, numbered from the start of the trace (cycle
18150), with the time of their rising edge in GTKWave (`t`, ps). A channel transfers in a cycle
with both `valid` and `ready` high. `RREADY` is always high. "retire" is the retire port, which
shows each instruction in the cycle it commits (the core's WB).

```text
row     t   I: AR addr   ARVALID ARREADY RVALID | D: AR addr   ARVALID ARREADY RVALID | retire
 31 44607  800000e0          1       1      1  |                    0       0      0  |
 32 44609  800000e0          0       0      0  |                    0       0      0  | 800000d8
 33 44611  800000e4          1       1      1  |                    0       0      0  |
 ...
 43 44631  800000f8          1       1      1  |                    0       0      0  |        <- fetch: AR of the lw
 44 44633  800000f8          0       0      0  |                    0       0      0  | 800000e8
 45 44635  800000f8          0       1      1  |                    0       0      0  |        <- its R (2 cycles later)
 ...
 54 44653  80000108          1       1      1  | 803fff74           1       1      0  |        <- load: AR (lw a2, 4(sp))
 55 44655  80000108          0       0      0  | 803fff74           0       0      0  |        <- waits (D-side wait)
 56 44657  8000010c          1       1      1  | 803fff74           0       1      1  | 800000f8  <- its R; the lw commits
 57 44659  8000010c          0       0      0  | 803fff80           1       1      0  |        <- next load's AR
 59 44663  80000110          0       0      0  | 803fff80           0       1      1  | 800000fc
```

(Rows 31 to 33 and 43 to 45 are exact; the `...` rows are the same pattern.)

**The fetch** (row 43 to row 45): the instruction master shows AR `0x800000f8` with `ARVALID` in
row 43, and the RAM takes it (`ARREADY`). The R comes in row 45, **2 cycles after the AR**: one
cycle of the RAM's synchronous read plus the one wait state. In rows 31 to 33 the master runs at
its best: the next AR (`0x800000e4`) leaves in the very cycle of the R of `0x800000e0`
(`ARVALID` and `RVALID` both high in row 33), and nothing in between. That is **one word every
2 cycles**, the rate the prediction rests on: one AR at a time, never two in flight.
Between rows 45 and 53 the master is slower still (3 cycles per word). The fetch unit's 4 slots
are full while the counter reads wait for serialization, so it does not ask for more. This is
the slack of the previous section.

**The load** (`lw a2, 4(sp)` at `0x800000f8`, address `0x803fff74`): its MEM stage shows AR in
row 54, and the RAM takes it at once. The R comes in row 56, 2 cycles later. The `lw` waits in
MEM in rows 54 and 55 (**2 D-side wait cycles**, hpm7) and commits in row 56. The data master
sends the next load's AR (`0x803fff80`) in row 57, and its R comes in row 59: 2 cycles again.
Meanwhile the instruction master keeps fetching (rows 54, 56, 58): **the fetches go on during the
load's wait**, which is why the D-side waits cost far fewer cycles than they count.

## Conclusion

One wait state on every RAM response costs this core **0.919 CPI on `qrcode-table-L`, 0.713 of it
in fetches**. The `Axi4LiteMaster` has one transaction outstanding, so with an answer 2 cycles
after the address it fetches at most one word every 2 cycles. A load or a store pays 2 cycles,
but the fetch side keeps fetching while it waits. The prediction from the number of fetches
(about 2 cycles each, plus the master's idle cycles) and of loads and stores (2 cycles each) was
exact to 17 cycles. Those 17 are counter reads whose serialization hides the slow fetch.
