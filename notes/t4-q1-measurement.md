# T4 Q1 measurement: wait states

The prediction in `notes/t4-q1.md` was pushed first at commit `e8c269f`; the gate of
`sim/task.mk` let the run start only then (`PREDICT T4.Q1: notes/t4-q1.md at e8c269f16b,
pushed`). The run is of that commit.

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
- **hpm8 = 28 instead of 32 (-4).** My model does not simulate the "other" cycles (the
  serialization of the two marker `csrw mcountinhibit` and the bubbles around them), so I kept the
  default run's 32. The region holds no other CSR instruction, and the idle cycles right before and
  after both markers are the same in both retire logs (`idle 2`), so I have not located these 4
  cycles yet. My guess, not checked: with the wait states, 4 cycles that were "other" overlap
  with a wait, and the total also drops by 4, so they are not charged to another event; a
  waveform around the markers would show where.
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

  So 16 more of the region's cycles fall outside the program's window: -4 (hpm8) - 16 = -20.

The CPI, the three wait-related events and every count of instructions are exact.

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
