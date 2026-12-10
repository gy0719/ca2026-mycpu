# T1 Q3 measurement: Dhrystone loop counts

The prediction was pushed first in commit `f298c6f`.  The prediction file
`notes/t1-q3.md` was not modified.

## Commands

```bash
cd ~/ca2026-mycpu/1-single-cycle
make -C ../software dhrystone LOOPS=1000 BUILD=../build/loops1000
make -C ../software dhrystone LOOPS=300 BUILD=../build/loops300
make sim ELF=../build/loops1000/sw/mycpu/rv32i/dhrystone.elf \
  SIM_ARGS="+retire-log=q3-1000.log"
make sim ELF=../build/loops300/sw/mycpu/rv32i/dhrystone.elf \
  SIM_ARGS="+retire-log=q3-300.log"
```

## Measurements

```text
LOOPS=1000
perf: cycles 489083
perf: instret 489082
perf: cycles/loop 489
cycles=521551 instret=521551

LOOPS=300
perf: cycles 146783
perf: instret 146782
perf: cycles/loop 489
cycles=178715 instret=178715
```

Both programs passed their Dhrystone checks and exited normally.  The whole
simulation has one retired instruction per cycle; the one-instruction
difference appears only in the program's counter window.

## Solving for the loop cost

Let `a` be the cycles per loop and `b` the cycles outside the loop.  The two
measurements give:

```text
489083 = 1000a + b
146783 =  300a + b
```

Subtracting the equations:

```text
a = (489083 - 146783) / (1000 - 300)
  = 342300 / 700
  = 489 cycles per loop
```

Then:

```text
b = 146783 - 300 * 489
  = 83 cycles outside the loop
```

Therefore the measured region is exactly:

```text
measured cycles = 489 * LOOPS + 83
```

The program prints `perf: cycles/loop 489` for both builds, which agrees with
the slope from the two independent measurements.  The prediction of 489 cycles
per loop was correct; the estimate of 200 outside-loop cycles was 117 cycles
too high.

## Why `perf: cycles` and `perf: instret` differ

I used `q3-1000.log`.  SimCtrl's counter addresses are:

```text
CYCLE_LO   = 0x10001008
CYCLE_HI   = 0x1000100c
INSTRET_LO = 0x10001010
INSTRET_HI = 0x10001014
```

At the beginning of the measured region, the low-word reads appear at these
log lines:

```text
CYCLE_LO:   line 11053, mem=r:10001008:4:...
INSTRET_LO: line 11093, mem=r:10001010:4:...
```

They are 40 log records apart, with 39 records strictly between them.  At the
end of the region:

```text
CYCLE_LO:   line 500136, mem=r:10001008:4:...
INSTRET_LO: line 500175, mem=r:10001010:4:...
```

They are 39 records apart, with 38 records strictly between them.  The same
high-low-high read sequence is used for both 64-bit counters; the relevant
high-word reads are also visible at `0x1000100c` and `0x10001014`.

Dhrystone reads `CYCLE` before `INSTRET` at both boundaries.  At the start,
the `INSTRET` sample is delayed by 40 records after the `CYCLE_LO` sample; at
the end it is delayed by only 39 records.  Thus the instruction-count window
starts relatively later by one instruction than it ends later, making
`perf: instret` one smaller than `perf: cycles`:

```text
489083 - 489082 = 1
```

This is counter sampling overhead, not a cycle in which the core failed to
retire an instruction.  The whole-run counts confirm that:

```text
cycles=521551 instret=521551
cycles=178715 instret=178715
```
