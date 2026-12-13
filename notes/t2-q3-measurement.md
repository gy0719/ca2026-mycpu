# T2 Q3 measurement: one division under the microscope

The run is the Q1 run (`T2.Q1.QR_TEXT` = `MYCPU P76154820 268`) on the 34-cycle
model, at commit `17efded`.

## Commands

```bash
cd ~/ca2026-mycpu/2-rv32im
# the Q1 run again, with a retire log, to find the division and its cycle
make sim ELF=../build/q1/sw/mycpu/rv32im/qrcode.elf \
  SIM_ARGS="+retire-log=q3-retire.log" > q3-retire.out
# the waveform: from a few cycles before the division, stopped shortly after it
make sim ELF=../build/q1/sw/mycpu/rv32im/qrcode.elf \
  SIM_ARGS="+trace=q3.fst +trace-start=141815 +max-cycles=141900" > q3.out
```

The second run ends with `sim: timeout after 141900 cycles` on purpose:
`+max-cycles` stops it so that `q3.fst` holds only the cycles around the
division.  The retire log gives the same totals as Q1
(`cycles=2325710 instret=2058776`, 7851 `idle 34` lines).

## The division chosen

It is the 5th division of the run (the first is at line 8569), at line 141696
of `q3-retire.log`:

```text
pc=80000768 inst=00300393 next=8000076c rd=7 val=00000003 ...
idle 34
pc=8000076c inst=0278e3b3 next=80000770 rd=7 val=00000002 ...
```

`0278e3b3` is `rem t2, a7, t2` (`rem x7, x17, x7`).  The operands, from the
records before it:

- `x17 = 11` (`0x0000000b`)
- `x7 = 3`, written by `li t2, 3` at `80000768`, the record just before

so it computes `11 rem 3 = 2`.

## Its cycle

A record without `idle` before it takes one cycle, and `idle n` stands for `n`
cycles.  Adding them from the top of the log gives the cycle of each record;
the sum agrees with the `mark` records (for example `mark cycle=520630` at
line 464235).  The `rem` retires in cycle **141859**, so its 34 waiting cycles
are 141825 to 141858.

## What the waveform shows

The values below were read from `q3.fst` (converted with
`fst2vcd q3.fst > q3.vcd`).  The trace's time unit is 1 ps and one cycle is
2 ps: cycle `c` starts at the rising edge at time `2c + 8261`, so the request
cycle 141825 is at 291911 ps and the response cycle 141859 at 291979 ps.

| Cycle | Divider state | `req.valid` | `req.ready` | `busy` | `resp.valid` | `done` | `completes` | PC | reg file `wen` |
|-------|---------------|-------------|-------------|--------|--------------|--------|-------------|----|----------------|
| 141825 | Idle (request accepted) | 1 | 1 | 0 | 0 | 0 | 0 | `8000076c` | 0 |
| 141826 | Setup | 1 | 0 | 1 | 0 | 0 | 0 | `8000076c` | 0 |
| 141827 to 141858 | Iterate (32 cycles) | 1 | 0 | 1 | 0 | 0 | 0 | `8000076c` | 0 |
| 141859 | Finish (response) | 1 | 0 | 1 | 1 | 1 | 1 | `8000076c` | 1 |
| 141860 | Idle | 0 | 1 | 0 | 0 | 1 | 1 | `80000770` | 0 |

The divider's registers (a register shows its new value in the cycle after the
one that writes it):

| Seen in cycle | After | `quotient` | `remainder` | `count` |
|---------------|-------|------------|-------------|---------|
| 141827 | the setup cycle | `0000000b` | `00000000` | 0 |
| 141828 | iteration 1 | `00000016` | `00000000` | 1 |
| 141829 | iteration 2 | `0000002c` | `00000000` | 2 |
| 141859 | iteration 32 (Finish) | `00000003` | `00000002` | 0 |

In the Finish cycle `quotient = 3` and `remainder = 2`: 11 = 3 x 3 + 2, and
`rem` returns the remainder, 2, which the retire log shows written to `x7`.

The waveform screenshots show both ends of the transaction.  The request and
the first two iterations are shown around 291905--291921 ps; the request is
accepted in cycle 141825 when `io_req_valid` and `io_req_ready` are both high.
The response is shown around 291975--291985 ps; in cycle 141859,
`io_resp_valid`, `execute.io_done`, `cpu.completes`, and `regs.io_wen` are high,
and the final registers are `quotient = 0x00000003`,
`remainder = 0x00000002`, and `count = 0`.

![Divider request, setup, and first two iterations](t2-q3-request-iterations.png)

![Divider response and completion](t2-q3-response.png)

## The two iterations by hand

Starting with `quotient = 0x0000000b`, `divisor = 3`, and
`remainder = 0`, the first two iterations are:

| Iteration | `quotient(31)` | `shifted = Cat(remainder, quotient(31))` | `fits = shifted >= 3` | New `remainder` | New `quotient` |
|-----------|----------------|------------------------------------------|------------------------|-----------------|----------------|
| 1 | 0 | `0x000000000` | false | 0 | `0x00000016` |
| 2 | 0 | `0x000000000` | false | 0 | `0x0000002c` |

For iteration 1, the quotient shifts from `0x0b` to `0x16`; for iteration 2,
it shifts from `0x16` to `0x2c`.  In both iterations the incoming remainder is
zero and the top quotient bit is zero, so `shifted` is zero, the divisor does
not fit, and the remainder stays zero.  These values match the waveform after
the first two iteration updates.

## If `completes` did not wait for the execute stage

In the request-acceptance cycle 141825, `io_req_valid` and `io_req_ready` are
both high, but the divider has not answered yet.  Therefore the correct
waveform has `execute.io_done = 0`, `cpu.completes = 0`, `regs.io_wen = 0`, and
no retire event.  The PC remains `0x8000076c`, and during setup and iteration
the register file is not written.

If `completes` did not wait for `execute.io_done`, the request cycle would be
treated as completed because the instruction and memory access were already
served.  The CPU would assert `retire.valid` and `regs.io_wen` immediately, then
advance the PC to `0x80000770` on the following cycle while the divider was
still computing.

The core-level `T2CpuSpec` fails first.  `T2ExecuteSpec` still passes 7 of 7
because Execute's `done` is correct, while `T2CpuSpec` fails all 4 tests.  Its
first failure is:

```text
div at index 3 (DIV_LATENCY = 34), cycle 0 of 34 (cycle 3 of the run): retire
```

The PC is still correct in that cycle, but `retire.valid` is already 1.
`StallSpec` would also fail.
