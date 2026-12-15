# T3 Q2 measurement: the tick divisor

The prediction in `notes/t3-q2.md` was pushed first at commit `eebbf9d`. Every run with
`TICK_DIVISOR=17` printed

```text
  PREDICT T3.Q2: notes/t3-q2.md at eebbf9d7bf, pushed
```

and its stamp names `pred=T3.Q2@eebbf9d7bf`.

## Commands

```bash
cd ~/ca2026-mycpu/3-csr-trap
make verilator TICK_DIVISOR=17
make sim TICK_DIVISOR=17 ELF=../build/sw/mycpu/rv32im_zicsr/irqtrap.elf \
  SIM_ARGS="+retire-log=../build/t3-q2/irqtrap.log" > ../build/t3-q2/irqtrap.out
make sim TICK_DIVISOR=17 ELF=../build/sw/mycpu/rv32im_zicsr/perf.elf > ../build/t3-q2/perf.out
make cosim-programs TICK_DIVISOR=17
# the default runs, for the comparison of the output
make verilator
make sim ELF=../build/sw/mycpu/rv32im_zicsr/irqtrap.elf
make sim ELF=../build/sw/mycpu/rv32im_zicsr/perf.elf
```

## Which lines change

`irqtrap`, default and `TICK_DIVISOR=17`:

```text
checksum: 88080046
ticks: 6
wfi: 2 more ticks, woken at least twice
mie: 00000000, mip.MTIP: 1, bad causes: 0
```

are the same in both runs. Only two lines differ:

```diff
-perf: 6 of 8 ticks landed in the checksum
-cycles=35528 instret=31550
+perf: 1 of 8 ticks landed in the checksum
+cycles=208227 instret=156253
```

`perf`: no line differs. Both runs print

```text
work: 50cc2483
perf: mcycle 3552
perf: minstret 1410
perf: event 1 (divider busy) 2142
perf: event 2 (taken branch or jump) 128
perf: event 3 (trap taken) 0
perf: event 4 (load-use stall) 0
perf: event 5 (flush bubble) 0
perf: event 6 (I-side wait) 0
perf: event 7 (D-side wait) 0
perf: event 8 (other) 0
partition: mcycle - minstret equals the sum of events 1, 4, 5, 6, 7, 8
traps in the loop: 0
taken branches counted: yes
cycles=17028 instret=12846
```

Why: `irqtrap`'s other lines are fixed by the program (the checksum does not depend on when an
interrupt lands; `main` waits for exactly 6, then 2 more ticks), and only how many ticks come
during the checksum and how long the program waits depend on `mtime`. `perf` reads only
`mcycle`, `minstret` and the hpm counters, which count clock cycles and events, and enables no
interrupt: `mtime` never enters it.

## Comparison with the prediction

| quantity | predicted | measured |
|---|---:|---:|
| `irqtrap` cycles | 208227 | 208227 |
| `irqtrap` instret | 156253 | 156253 |
| `irqtrap` cycles - instret | 51974 | 51974 |
| `perf:` line | `1 of 8` | `1 of 8` |
| `perf` | unchanged | unchanged |
| cosim records of `irqtrap` | 156261 in 208227 cycles | 156261 in 208227 cycles |

The timeline in the retire log (cycles from 0; the program's `mtime` reads shown in decimal):

| tick | predicted cycle | measured cycle | instruction preceded | `mtime` the handler read (predicted) |
|---:|---:|---:|---|---|
| 1 | 25551 | 25551 | `80000230` (checksum) | `0x5e1` = 1505 (1505) |
| 2 | 51085 | 51085 | `80000268 bgeu` | `0xbbf` = 3007 (3007) |
| 3 | 76619 | 76619 | `80000268 bgeu` | `0x119d` = 4509 (4509) |
| 4 | 102153 | 102153 | `80000268 bgeu` | `0x177b` = 6011 (6011) |
| 5 | 127687 | 127687 | `80000268 bgeu` | `0x1d59` = 7513 (7513) |
| 6 | 153221 | 153221 | `80000268 bgeu` | none (none) |
| 7 | 179182 | 179182 | `800002e0` (after `wfi` 1) | `0x292e` = 10542 (10542) |
| 8 | 204716 | 204716 | `800002e0` (after `wfi` 2) | none (none) |

The spin loop and its exit:

```text
28240:  pc=80000264 ... mem=r:800020a4:4:00000001   (lw ticks = 1: the spin begins)
153278: pc=80000268 inst=fef77ee3 next=80000264 ... (bgeu after tick 6, old ticks = 5)
153279: pc=80000264 ... mem=r:800020a4:4:00000006   (lw ticks = 6)
153280: pc=80000268 inst=fef77ee3 next=8000026c ... (not taken)
153281: pc=8000026c ...                             (the loop has exited)
```

The first WFI:

```text
153680: pc=8000029c ... mem=r:0200bff8:4:00002350   (mtime = 9040: mtimecmp = 10540)
153694: pc=800002d4 ...
153695: idle 25485                                  (wfi waits)
179180: pc=800002d8 inst=10500073 ...               (wfi retires: 179180 = 17 x 10540)
179181: pc=800002dc ... csr=300:00001888 ...        (csrs mstatus: MIE = 1)
179182: pc=800002e0 inst=00000000 ... trap=80000007:00000000 ... (tick 7)
```

The idle runs:

```text
     30 idle 34       (printf divisions)
      1 idle 25485    (wfi 1)
      1 idle 25461    (wfi 2)
```

so `cycles - instret` = 30 x 34 + 25485 + 25461 + 8 traps = 51974.

## The change of `irqtrap`'s cycle count

```text
208227 - 35528 = 172699 = 124703 + 47996
```

- **124703**: the `while (ticks < TICKS)` loop exits in cycle 153281 instead of 28578. With
  `mtime` 17 times slower, `PERIOD` = 1500 ticks is 25500 cycles, so only tick 1 comes during the
  checksum, and `main` spins until tick 6 (cycle 153221, about 6 x 25500). Before the exit,
  neither run has a divider or WFI idle cycle, and both contain the same six trap cycles (a
  trap has a record but retires nothing). So the 124703 extra cycles each retire one
  instruction, and `instret` grows by the same 124703: 31550 + 124703 = 156253.
- **47996**: the two WFIs wait 25485 + 25461 cycles instead of 1485 + 1465, about
  17 x `PERIOD` instead of `PERIOD` each.

The risk noted in the prediction did not happen: the WFI section's `mtime` read in cycle
153680 = 17 x 9040 saw 9040, so the CLINT's prescaler is in phase with the cycle count
(`mtime` = `floor(cycle / 17)`).

## Why `make cosim-programs TICK_DIVISOR=17` still agrees

```text
PASS irqtrap: 156261 records in 208227 cycles (51966 without a record) agree with the golden model, exit 0
PASS perf: 12846 records in 17028 cycles (4182 without a record) agree with the golden model, exit 0
```

All 16 programs pass. The golden model's CLINT (`ClintModel`) is built with the same divisor,
and the model takes each timer interrupt from the `mip` of the core's records, as the README
says for `irqtrap`. So the model takes every interrupt in the same record as the core, and the
rest of the run (the spin loop, the WFI waits) is the same instruction stream on both sides.
The 51966 cycles without a record are `cycles - instret` = 51974 less the 8 trap cycles, which
have a record but retire nothing.
