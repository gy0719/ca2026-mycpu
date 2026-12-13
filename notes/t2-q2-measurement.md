# T2 Q2 measurement: when is libgcc faster than the divider?

Dhrystone loop count (`T2.Q2.LOOPS` from `make my-params`): `800`

Both runs are on the 34-cycle model, at commit `04bc23c`.

## Commands

```bash
cd ~/ca2026-mycpu/2-rv32im
make -C ../software dhrystone LOOPS=800 ARCH=rv32i  BUILD=../build/q2
make -C ../software dhrystone LOOPS=800 ARCH=rv32im BUILD=../build/q2
make sim ELF=../build/q2/sw/mycpu/rv32i/dhrystone.elf \
  SIM_ARGS="+retire-log=q2-rv32i.log" > q2-rv32i.out
make sim ELF=../build/q2/sw/mycpu/rv32im/dhrystone.elf \
  SIM_ARGS="+retire-log=q2-rv32im.log" > q2-rv32im.out
```

## The program's numbers and the harness's numbers

| Build | `perf: cycles` | `perf: instret` | `perf: cycles/loop` | DMIPS/MHz*1000 | harness `cycles` | harness `instret` |
|-------|----------------|-----------------|---------------------|----------------|------------------|-------------------|
| `rv32i`  | 391283 | 391282 | 489 | 1163 | 423535 | 423535 |
| `rv32im` | 388883 | 388882 | 486 | 1170 | 417865 | 416437 |

The `perf:` lines, as the program printed them:

```text
rv32i:  perf: cycles 391283 / instret 391282 / cycles/loop 489 / DMIPS/MHz*1000 1163
rv32im: perf: cycles 388883 / instret 388882 / cycles/loop 486 / DMIPS/MHz*1000 1170
```

## Where the divisions are

```bash
grep '^idle' q2-rv32im.log | sort | uniq -c
grep -n '^mark' q2-rv32im.log q2-rv32i.log
```

```text
q2-rv32im.log:     42 idle 34
q2-rv32im.log:11031:mark cycle=11030 instret=11030
q2-rv32im.log:399998:mark cycle=399996 instret=399996
q2-rv32i.log:11031:mark cycle=11030 instret=11030
q2-rv32i.log:402398:mark cycle=402396 instret=402396
```

The first `idle 34` line of `q2-rv32im.log` is at line 413987, after the second
marker.

The `perf: cycles` value covers only the interval between the two `mark`
records, which is the timed Dhrystone loop.  The 42 `idle 34` records in the
`rv32im` log all occur after the second marker; therefore, those divider waits
are not included in `perf: cycles`.

This is also visible in the harness totals:

```text
417865 - 416437 = 1428 = 42 * 34
```

The divider stalls account for the difference between the harness's `cycles`
and `instret`, but not for the timed benchmark result.  Inside the timed
interval, the `rv32im` marker difference is
`399996 - 11030 = 388966` cycles and the same number of instructions, so there
are no divider stalls there.

The small 2400-cycle improvement comes from multiplication, not division.  In
the timed loop, `Proc8` multiplies a value by the constant 204.  The `rv32im`
build uses two instructions, `li a6,204` and `mul a6,a4,a6`, while the `rv32i`
build has no `mul` instruction and expands this constant multiplication into
five shift-and-add instructions.  Thus each call to `Proc8` costs three extra
instructions in the `rv32i` build, and `Proc8` runs once per loop:

```text
3 * 800 = 2400
```

The program's printed values show the same difference in retired instructions:

```text
391282 - 388882 = 2400
391283 - 388883 = 2400
```

Because this is a single-cycle core, those three extra instructions per call
also account for 2400 extra cycles.  Hardware M therefore shortens the
constant multiplication in `Proc8`, while the divisions are outside the timed
loop.

## One division, and the libgcc call that computes the same

The libgcc division routines of the `rv32i` build
(`../build/q2/sw/mycpu/rv32i/dhrystone.dis`):

```text
80002270 <__divsi3>:
80002278 <__hidden___udivsi3>:
800022c0 <__umodsi3>:
800022f4 <__modsi3>:
```

I chose the `remu` at line 414043 of `q2-rv32im.log`:

```text
pc=80001308 inst=033577b3 ... rd=15 val=00000003
```

The instruction is `remu a5, a0, s3`.  The preceding register writes show
`a0 = 3` and `s3 = 10`, so this computes `3 % 10 = 3`.  The preceding line is
`idle 34`, which is the hardware divider's fixed wait for this operation.

The matching `rv32i` call is at line 418667, where the caller jumps to
`__umodsi3` at `0x800022c0`.  The routine entry is line 418668 and the final
`jr t0` is line 418683.  Counting from the routine entry through its return
gives 16 retired instructions.  This count excludes the caller's `jal` at
line 418667; including that call-site instruction would give 17.

## When libgcc needs fewer cycles than the divider

For the chosen unsigned remainder, the operands are `3` and `10`.  The first
loop in `__hidden___udivsi3` shifts the divisor left until it is at least as
large as the dividend.  Since `10 >= 3` already, that loop performs no left
shifts.  The second loop only needs its minimal pass before the shifted divisor
becomes zero, and no subtraction is needed because the dividend is smaller
than the divisor.

The number of iterations in these loops depends on the relative magnitudes
(more precisely, their bit lengths) of the dividend and divisor.  Small
dividends with a divisor that is already larger require very few iterations.
For `3 % 10`, libgcc retires 16 instructions, whereas the hardware divider
always waits 34 cycles for an ordinary division.  Under this single-cycle
core, the libgcc implementation is therefore faster for this pair.
