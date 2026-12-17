# T5 Q3 measurement: a device access

The prediction is `notes/t5-q3.md`, with the program `software/programs/storeloop` (commit
`d843bce`, pushed before this run; the run's stamp shows `head=d843bce6c198`). Default parameters:
`VARIANT=Forward`, `RAM_WAIT=0`, `SYNC_READ=1`.

Commits (`git log --format='%h %ad %s' -- notes/`):

```text
<this commit>  Measure the cost of a device store for T5 Q3
d843bce Thu Dec 17 22:00:56 2026 +0800 Predict the cost of a device store for T5 Q3
```

## Run

```bash
cd ~/ca2026-mycpu/5-soc
make sim ELF=../build/sw/mycpu/rv32im_zicsr/storeloop.elf \
    SIM_ARGS="+retire-log=../build/q3.log +trace=../build/q3.fst"
```

```text
................................................................
storeloop: 64 stores to PUTC, 64 stores to the RAM, buf[7] = '.'
cycles=3810 instret=1756
```

The output equals `expected.txt`: 64 dots, one per `PUTC` store, so each store reached SimCtrl
exactly once.

## Prediction and measurement

From the retire log (`idle <n>` lines are the empty commit cycles before the next record):

| | predicted | measured |
|---|---:|---:|
| `PUTC` loop: cycles per store (steady state) | 3 | **3** (`idle 2` before every `sw` but the first) |
| RAM loop: cycles per store | 2 | **2** (`idle 1`) |
| `PUTC` loop: one iteration (bnez to bnez) | 29 | **29, 29, 29, 29, 29, 29, 29** |
| RAM loop: one iteration | 21 | **21, 21, 21, 21, 21, 21, 21** |
| `PUTC` loop: first `sw` record to last `bnez` record, both included | 227 | **227** |
| RAM loop: the same | 164 | **164** |
| T4, either loop (measured before) | 94 | 94 |

**Every number is exact.** One iteration in steady state, as the log shows it:

```text
PUTC loop                       RAM loop
pc=80000080 bnez                pc=800000b4 bnez
idle 5                          idle 4
pc=8000005c sw                  pc=80000090 sw
idle 2                          idle 1
pc=80000060 sw                  pc=80000094 sw
... idle 2 before each sw       ... idle 1 before each sw
pc=8000007c addi                pc=800000b0 addi
pc=80000080 bnez                pc=800000b4 bnez
```

`idle 5` = 2 flush bubbles + 1 I-side wait (the redirect, as in Q1) + the first `sw`'s 2 D-side
waits. `idle 4` is the same with 1 D-side wait. The first iteration, entered in sequence, has
`idle 2` (`PUTC`) and `idle 1` (RAM) before its first `sw` too: only that store's own waits.

**A store to `PUTC` costs 3 cycles, a store to the RAM 2, and on T4 both cost 1.** Per iteration of
8 stores the difference is 8 cycles (29 - 21), so 1 cycle per store, all of it D-side wait.

## The waveform: one `PUTC` store, cycle by cycle

From `build/q3.fst` (`gtkwave build/q3.fst build/q3.gtkw`), the first `sw` (`8000005c`) of the
loop's third iteration. Rows are clock cycles of the trace, `t` the time of their rising edge in
GTKWave. "D master" is the data master's interface. "Shell" is the `MemPortSlave` of SimCtrl
(`shell_2`): its AXI `READY`s and its request to the device. `putc` is SimCtrl's output to the
console. `BREADY` and `RREADY` are 1 in every cycle, and AR and R are idle throughout.

```text
                   D master                         | shell (SimCtrl)                    | SimCtrl | retire
row    t    AWVALID AWREADY WVALID WREADY BVALID     | AWREADY WREADY req.valid req.ready  | putc    |
157  4091      0       0       0      0      0       |    1      1       0         1      |   0     |          flush
158  4093      0       0       0      0      0       |    1      1       0         1      |   0     |          flush
159  4095      0       0       0      0      0       |    1      1       0         1      |   0     |          I-side wait
160  4097      1       1       1      1      0       |    1      1       0         1      |   0     |          m:   AW and W transfer
161  4099      0       0       0      0      0       |    0      0       1         1      |   1     |          m+1: SimCtrl takes it, prints '.'
162  4101      0       0       0      0      1       |    1      1       0         1      |   0     | 8000005c m+2: B transfer, the sw commits
163  4103      1       1       1      1      0       |    1      1       0         1      |   0     |          next sw: AW and W (m+3)
164  4105      0       0       0      0      0       |    0      0       1         1      |   1     |
165  4107      0       0       0      0      1       |    1      1       0         1      |   0     | 80000060
```

- **Cycle m (row 160):** the `sw` enters MEM, and the data master raises `AWVALID` and `WVALID`
  together, with address `0x10001004`. The crossbar passes them to the shell in the same cycle.
  Its one-entry buffers are empty (`AWREADY` = `WREADY` = 1), so **AW and W both transfer in this
  cycle.**
- **Cycle m+1 (row 161):** nothing on the bus. The shell's buffers are full (its `AWREADY` and
  `WREADY` are 0), and it offers the store to SimCtrl (`req.valid`), which takes it at once
  (`req.ready`). **The side effect happens here, exactly once**: `putc` is valid for this one cycle.
  The shell registers the response.
- **Cycle m+2 (row 162):** `BVALID` from the shell's register, `BREADY` 1: **B transfers**, the
  master answers the core, and the `sw` commits (retire `8000005c`).
- **Cycle m+3 (row 163):** the next `sw` is in MEM and its AW and W transfer at once. One store
  every 3 cycles.

The `sw` waits in MEM in rows 160 and 161: **2 D-side waits**.

A RAM store for comparison (third iteration of the RAM loop, address `0x80001d48`):

```text
row    t    AWVALID AWREADY WVALID WREADY BVALID   retire
405  4587      1       1       1      1      0
406  4589      0       1       0      0      1     80000090   B in the next cycle: 2 cycles
407  4591      1       1       1      1      0              next sw
```

The RAM's write channel performs the write in the cycle of the AW and W transfer, and its B
register answers in the next one: **1 D-side wait**.

### The difference, and where it comes from

| | cycle m | m+1 | m+2 |
|---|---|---|---|
| RAM | AW, W transfer; the word is written | B, commit | (next store) |
| `PUTC` | AW, W transfer into the shell's buffers | the shell offers the request; SimCtrl takes it | B, commit |

- **The crossbar adds no cycle.** The AW and W that the master raises in row 160 are taken by the
  shell in row 160, and the B the shell raises in row 162 reaches the master in row 162.
- **The `MemPortSlave` adds 1 cycle per access.** It takes AW and W into registers and shows the
  device a request only from registers, in the next cycle, one request at a time. That is what
  makes a side effect happen exactly once per AXI transaction, whatever the master does, and it
  costs one cycle that the RAM, which writes straight from the AXI transfer, does not pay. A
  device on T4's `MemPort` answers in the cycle of the request, so there the store costs 1 cycle
  like any other.

## One detail I predicted wrongly: the READYs while no VALID is up

My prediction's tables had `AWREADY` and `WREADY` = 1 at the master in the cycle of B (m+2), for
both stores. The core shows something else, which changes no cycle count:

- **`PUTC`, row 162: the master sees `AWREADY` = `WREADY` = 0**, although the shell's own are 1.
  In that cycle the data master shows no `AWVALID`, so the arbiter of the shared SimCtrl port
  gives the write channel to the I side (`w_low := Mux(w_free, !io.high.aw.valid, w_owner)`: "low"
  when "high" does not ask, exercise 5.2). The `READY` routed back to D is then 0.
- **RAM, row 406: the master sees `WREADY` = 0** (`AWREADY` 1). The decoder passes a W on only when
  it knows the slave (`w_known = routed || io.master.aw.valid`). With no AW offered and the
  previous write's B in this cycle, it does not, so it holds W off.

Both are `READY`s without a `VALID`. AXI does not care what they are: a transfer needs both
signals high. In each case the `READY` is back to 1 in the cycle a `VALID` comes (rows 163 and
407). So in each cycle of a store, the signals that are high together are exactly the ones I
predicted: AW and W in m, the device's request in m+1, B in m+2.
