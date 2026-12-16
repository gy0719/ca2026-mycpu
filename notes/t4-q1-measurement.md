# T4 Q1 measurement: wait states

The prediction in `notes/t4-q1.md` was pushed first at commit `e8c269f`; the gate of
`sim/task.mk` let the run start only then (`PREDICT T4.Q1: notes/t4-q1.md at e8c269f16b,
pushed`). The run is of that commit.

Commits (`git log --format='%h %ad %s' -- notes/`):

```text
3f8cdfc Wed Dec 16 12:35:03 2026 +0800 Measure the wait states of T4 Q1
e8c269f Wed Dec 16 10:52:51 2026 +0800 Predict the wait states of T4 Q1
```

## Command

```bash
cd ~/ca2026-mycpu/4-pipeline
make bench-one I_WAIT=3 D_WAIT=2 VARIANT=EarlyBranch BENCH_OUT=../build/q1.csv
```

The Dhrystone row of `../build/q1.csv`:

```text
task,variant,arch,benchmark,cycles,instret,cpi,score,score_unit,run_cycles,run_instret,run_cpi,exit,hpm_cycles,hpm_instret,hpm1,hpm2,hpm3,hpm4,hpm5,hpm6,hpm7,hpm8
T4,EarlyBranch+i3+d2,rv32im_zicsr,dhrystone,605051,243020,2.490,470,DMIPS/MHz*1000,683948,273369,2.502,0,605111,243041,0,43509,0,35000,23009,111027,193006,28
```

## Prediction and measurement

| Dhrystone, `EarlyBranch` | no wait states | predicted | measured | measured - predicted |
|---|---:|---:|---:|---:|
| cycles (program's region) | 321538 | 605071 | **605051** | -20 |
| instret | 243020 | 243020 | **243020** | 0 |
| CPI | 1.323 | 2.490 | **2.490** | 0 |
| hpm_cycles | 321582 | 605115 | **605111** | -4 |
| hpm_instret | 243041 | 243041 | **243041** | 0 |
| hpm1 divider busy | 0 | 0 | **0** | 0 |
| hpm2 taken branch or jump | 43509 | 43509 | **43509** | 0 |
| hpm4 load-use stall | 35000 | 35000 | **35000** | 0 |
| hpm5 flush bubble | 43509 | 23009 | **23009** | 0 |
| hpm6 I-side wait | 0 | 111027 | **111027** | 0 |
| hpm7 D-side wait | 0 | 193006 | **193006** | 0 |
| hpm8 other | 32 | 32 | **28** | -4 |

Check of the partition: 243041 + 0 + 35000 + 23009 + 111027 + 193006 + 28 = 605111.

**The CPI of Dhrystone goes from 1.323 to 2.490 (+1.167)**, DMIPS/MHz x 1000 from 885 to 470.
Per instruction (243041 in the region):

| event | cycles | per instruction |
|---|---:|---:|
| hpm7 D-side wait | 193006 | 0.794 |
| hpm6 I-side wait | 111027 | 0.457 |
| hpm5 flush bubble | 23009 - 43509 = -20500 | -0.084 |
| hpm8 other | -4 | 0.000 |
| total change | 283529 | 1.167 |

## Each event against the prediction

- **hpm7 = 193006 = 2 x 96503, exactly as predicted.** Each of the 96503 RAM accesses (58000 loads,
  38503 stores) waits 2 cycles in MEM, and a D-side wait is first in the partition, so none is
  hidden.
- **hpm6 = 111027, exactly as predicted.** The redirects alone would give 3 x 43509 = 130527; the
  data waits hide 20500 of those cycles (the fetch unit keeps fetching while MEM waits), and the
  depth of 4 adds 1000 that a depth of 5 would not have (the model gives 110027 with depth 5).
- **hpm5 = 23009, exactly as predicted**: 20500 flush bubbles are overwritten in EX while MEM
  waits for its data, so they never reach MEM and are counted as hpm7 instead.
- **hpm4 = 35000, unchanged as predicted**: a load waiting in MEM keeps its consumer in ID, but only
  one load-use bubble per stall reaches MEM.
- **hpm8 = 28 instead of 32 (-4): four serialization cycles that the I-side wait hides.** My
  model does not simulate "other", so I kept the default run's 32. I located the 4 cycles with a
  waveform of each run, recorded from the start marker on (`+trace-start`). I listed every cycle
  in which `mhpmcounter10` (event 8, "other") counts, with what ID, EX and MEM hold:

  | where the "other" cycles are (instruction waiting in ID) | default | `I_WAIT=3 D_WAIT=2` |
  |---|---:|---:|
  | behind the start marker `csrw mcountinhibit, zero` (`80002134`) | 2 | 2 |
  | in `read_cycle` and `read_instret` (`rdcycleh`, `rdcycle`, ... `bne`, `ret`), 4 calls | 28 | 24 |
  | before the stop marker `csrw mcountinhibit` (`80002010`, `80002014`) | 2 | 2 |
  | total | 32 | **28** |

  The program reads `mcycle` and `minstret` right after the start marker and right before the
  stop marker, through four calls (`jal read_cycle` at `8000080c` and `800008e8`, `jal
  read_instret` at `8000081c` and `800008f4`). Each function begins with a counter read
  (`rdcycleh` at `80000044`, `rdinstreth` at `80000058`), and a CSR instruction waits in ID
  until EX and MEM are empty. Around the first call:

  ```text
  default (time: ID EX MEM)                   I_WAIT=3 D_WAIT=2
  38179: jal   -    134                       65569: jal   -    -
  38181: -     jal  -                         65571: -     jal  -
  38183: 044   -    jal   <- rdcycleh waits   65573: -     -    jal
  38185: 044   -    -     (leaves)            65575: -     -    -      I-side wait
  38187: 048   044  -                         65577: -     -    -      I-side wait
                                              65579: 044   -    -     (leaves at once)
  ```

  - **Default:** the `jal` redirects from ID, and its target reaches ID two cycles later (after
    one flush bubble). At that point the `jal` is still in MEM. So `rdcycleh` waits 1 cycle for it to commit, and that bubble is "other".
  - **`I_WAIT=3`:** the target arrives 3 cycles later. By then the `jal` has committed and EX
    and MEM are empty, so `rdcycleh` leaves ID at once. The cycle that it waited is now part of
    the I-side wait of the redirect, which was counted as hpm6 anyway.

  1 cycle × 4 calls = **4 cycles**. They disappear from the total as well, not only from hpm8
  (hpm_cycles 605111 against 605115). My prediction added 3 I-side wait cycles to each redirect
  on top of the default cycles, so it counted these 4 cycles twice. The other serialization
  cycles of the functions (each CSR read waiting for the one before it, and the instruction after
  the last one) are the same in both runs: 6 per call, besides this first wait.
- **Program cycles: -20.** The program's own count (`perf: cycles`) reads `mcycle` inside the
  marker functions, so the hpm region is longer than the program's by a few instructions of those
  functions: 44 cycles without wait states, 60 with them. My prediction assumed this boundary did
  not change. It does: each return from a marker function is a redirect, and the retire log shows
  its idle cycles growing from 1 to 4 (the 3 I-side wait cycles):

  ```text
  no wait states                         I_WAIT=3 D_WAIT=2
  pc=80000068 inst=00008067 (ret)        pc=80000068 inst=00008067 (ret)
  idle 1                                 idle 4
  pc=800008f8 ...                        pc=800008f8 ...
  ```

  So 16 more of the region's cycles fall outside the program's window. With the 4 cycles of hpm8
  above: -4 - 16 = -20.

The CPI, the three wait-related events and every count of instructions are exact, and both
differences (hpm8 -4, program cycles -20) are located.

## Is a fetch depth of 4 enough for `I_WAIT=3`?

No. A request occupies a slot of `fetchDepth` from the cycle after it is accepted until ID takes
its instruction: `I_WAIT` cycles in flight, then one in the queue. To send a request in every
cycle, `I_WAIT + 1` slots are taken when the next one is decided, so the unit needs

```text
depth >= I_WAIT + 2   ->   I_WAIT = 3 needs depth 5
```

With depth 4 it hands ID only 4 instructions every 5 cycles on straight-line code. Checked against
hpm6:

- the measured hpm6, 111027, is the model's value for depth 4; with depth 5 the model gives
  110027, so **the missing slot costs 1000 cycles** of Dhrystone here;
- it costs so little because Dhrystone's straight-line runs are short (5.6 instructions between
  redirects on average) and because the data waits refill the queue; without data wait states
  the same model gives hpm6 = 170028 with depth 4 against exactly 3 x 43509 = 130527 with
  depth 5 (39501 cycles, 0.16 CPI);
- the README's worked example (`I_WAIT=2`, depth 4 = `I_WAIT + 2`) has hpm6 = 256 = 2 x hpm2
  exactly: no straight-line loss when the depth is enough.
