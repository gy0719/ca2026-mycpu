# T2 Q1 measurement: counting divisions without looking at them

QR text (`T2.Q1.QR_TEXT` from `make my-params`): `MYCPU P76154820 268`

Both runs are of commit `2e92d0c` (the stamp of each run names it).

## Commands

```bash
cd ~/ca2026-mycpu/2-rv32im
make -C ../software qrcode ARCH=rv32im QR_TEXT='MYCPU P76154820 268' BUILD=../build/q1
make sim ELF=../build/q1/sw/mycpu/rv32im/qrcode.elf \
  SIM_ARGS="+retire-log=q1-div34.log" > q1-div34.out
make sim ELF=../build/q1/sw/mycpu/rv32im/qrcode.elf DIV_LATENCY=66 \
  SIM_ARGS="+retire-log=q1-div66.log" > q1-div66.out
```

## The four numbers (whole runs)

| Model | cycles | instret | cycles - instret |
|-------|--------|---------|------------------|
| `DIV_LATENCY=34` | 2325710 | 2058776 | 266934 |
| `DIV_LATENCY=66` | 2576942 | 2058776 | 518166 |

Last line of each run:

```text
DIV_LATENCY=34: cycles=2325710 instret=2058776
DIV_LATENCY=66: cycles=2576942 instret=2058776
```

## What one special case costs

Measured with `muldiv`, which divides by zero and `MIN / -1` on purpose:

```bash
make sim ELF=../build/sw/mycpu/rv32im/muldiv.elf \
  SIM_ARGS="+retire-log=muldiv-div34.log"
make sim DIV_LATENCY=66 ELF=../build/sw/mycpu/rv32im/muldiv.elf \
  SIM_ARGS="+retire-log=muldiv-div66.log"
grep '^idle' muldiv-div34.log | sort | uniq -c
grep '^idle' muldiv-div66.log | sort | uniq -c
```

| Model | `idle` lines of a special case | `idle` lines of any other division |
|-------|-------------------------------|------------------------------------|
| `DIV_LATENCY=34` | 42 x `idle 1` | 2486 x `idle 34` |
| `DIV_LATENCY=66` | 42 x `idle 1` | 2486 x `idle 66` |

## Computing the counts from the four numbers

The calculation uses two assumptions.  First, the only cycles without a
retired instruction are divider wait cycles.  This is true for this run because
the QR encoder uses PUTC rather than waiting for a full UART, and the retire
logs account for the complete difference: `7851 * 34 = 266934` and
`7851 * 66 = 518166`.  Second, both runs execute the same numbers of ordinary
and special-case divisions.  The retire-log confirmation below verifies this
for this input.

Let `N` be the number of ordinary divisions and `S` the number of special-case
divisions.  An ordinary division contributes `DIV_LATENCY` idle cycles, while a
special case contributes one idle cycle.  Therefore:

```text
266934 = 34N + S
518166 = 66N + S
```

Subtracting the first equation from the second eliminates `S`:

```text
518166 - 266934 = (66 - 34)N
251232 = 32N
N = 7851
```

Substituting this value into the first equation gives:

```text
S = 266934 - 34 * 7851
S = 0
```

Thus this QR run executed 7,851 ordinary divisions and no special-case
divisions.

## Confirmation from the retire log

```bash
grep '^idle' q1-div34.log | sort | uniq -c
grep '^idle' q1-div66.log | sort | uniq -c
```

```text
q1-div34.log:   7851 idle 34
q1-div66.log:   7851 idle 66
```

No `idle 1` line appears in either log.

The retire logs confirm the calculation exactly.  `q1-div34.log` contains
7,851 lines of `idle 34`, and `q1-div66.log` contains 7,851 lines of
`idle 66`.  Neither log contains an `idle 1` line, confirming that the run had
no division-by-zero or signed-overflow special case.

## Does instret differ between the two models?

The program's own `perf:` lines, from the two runs:

| ECC level | cycles (34) | cycles (66) | instret (both) |
|-----------|-------------|-------------|----------------|
| L | 514290 | 568978 | 456175 |
| M | 514537 | 569321 | 456320 |
| Q | 514891 | 566155 | 460414 |
| H | 715208 | 802632 | 622311 |

`instret` is the same in both whole runs: 2,058,776 instructions.  Changing the
divider latency changes only the number of non-retiring wait cycles for this
input; it does not change the instructions executed by this QR program, so it
does not change the instruction count.

The four `perf:` measurements in this run have six-digit cycle counts in both
models:

```text
514290, 568978, 514537, 569321, 514891, 566155, 715208, 802632
```

Consequently, printing the measurements takes the same instruction path in
both runs.  The default text mentioned in the README is different: on the
66-cycle model, one or more printed cycle counts cross a decimal-digit boundary
and require an additional digit.  The formatting code then retires extra
instructions; for that text the total increase is 22 instructions.  In that
case, the two runs do not execute exactly the same instruction stream, so the
assumption that the division counts are identical would no longer be safe
without checking the logs.  The extra digit is also produced by additional
decimal-formatting work, which can include another divide-by-10 or remainder
operation.

That does not happen for `MYCPU P76154820 268`, because all of its printed
cycle counts remain six digits.  Here the equal whole-run `instret` values and
the identical count of 7,851 ordinary-division idle lines establish that the
two runs have the same division count.
