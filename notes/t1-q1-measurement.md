# T1 Q1 measurement: UART console at divider 8

The prediction in `notes/t1-q1.md` was pushed first at commit `1d7912d`.

## Commands

```bash
cd ~/ca2026-mycpu/1-single-cycle
make verilator UART_DIVIDER=8
make -C ../software strings CONSOLE_UART=1 BUILD=../build/uart
make sim UART_DIVIDER=8 \
  ELF=../build/uart/sw/mycpu/rv32i/strings.elf \
  SIM_ARGS="+retire-log=q1.log"
```

The environment did not provide the `lz4` development symlink required by the
default FST build, so the model build used the existing Verilator `lz4.h` and
runtime library through temporary include and linker paths.  This did not
change the RTL or the simulation parameters.

The final simulator output was:

```text
cycles=41658 instret=41658
```

## Comparison

```text
UART cycles  - SimCtrl cycles  = 41658 - 33624 = 8034
UART instret - SimCtrl instret = 41658 - 33624 = 8034
```

The prediction that `cycles = instret` was correct.  The core did not have
hardware idle cycles while waiting for a full UART: `q1.log` contains zero
lines beginning with `idle`.

## Where the extra instructions came from

The program printed 232 bytes.  The UART helper path adds approximately 12
instructions per character compared with the SimCtrl console:

```text
232 * 12 = 2784 instructions
```

The polling loop is at `uart_putc` addresses `0x8000133c` through
`0x80001354`.  Each polling attempt contains seven instructions.  The log has
982 executions of the loop branch at `0x80001354`; one attempt per character
was successful, so the number of unsuccessful polls was:

```text
982 - 232 = 750 unsuccessful polls
750 * 7 = 5250 instructions
```

The total increase is therefore:

```text
2784 + 5250 = 8034 instructions
```

This exactly matches the measured increase from 33,624 to 41,658.  The
compiler inlined `uart_status` into `uart_putc`, so the status-poll activity
appears in the `uart_putc` address range rather than as calls to a separate
`uart_status` function.

## Second-divider prediction (before measurement)

I choose `UART_DIVIDER = 36` for the second run.

The UART frame still has 10 bits, so one byte now takes:

```text
10 * 36 = 360 cycles
```

At divider 8 the measured run already needed 41,658 cycles and filled the FIFO
during output bursts.  At divider 36, the UART is much slower than the program:
the SimCtrl run averages about 145 cycles per output byte, while the UART needs
360 cycles per byte.  After the FIFO's initial 9-byte cushion, the UART should
therefore determine most of the run time.

There are 232 output bytes, so a first estimate for the saturated portion is:

```text
(232 - 9) * 360 = 80280 cycles
```

Allowing for the instructions before the first output and after the last one,
I predict:

```text
cycles  ≈ 81000
instret ≈ 81000
```

The equality is still expected: `uart_putc` polls `STATUS` before writing, so a
full FIFO should add retired polling instructions rather than non-retiring
hardware idle cycles.

## Second-divider measurement

After pushing commit `b2ab201`, I ran the same program with
`UART_DIVIDER = 36` and recorded the result in `q1-div36.log`:

```text
cycles=96349 instret=96349
```

The comparison with the SimCtrl baseline is:

```text
96349 - 33624 = 62725 cycles and retired instructions
```

The prediction of approximately 81,000 was low by 15,349.  The prediction that
`cycles = instret` was correct, and the log again contains zero `idle` lines.

The second log contains 8,795 executions of the polling branch at
`0x80001354`.  Subtracting the 232 successful status checks gives 8,563
unsuccessful polls:

```text
232 * 12 = 2784 helper instructions
8563 * 7 = 59941 polling instructions
2784 + 59941 = 62725 extra instructions
33624 + 62725 = 96349
```

The simple saturated-frame estimate omitted the cost of the many polling
instructions themselves, which explains why it underestimated the total.
