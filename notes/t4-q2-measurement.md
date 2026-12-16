# T4 Q2 measurement: one hazard, three variants

The prediction is `notes/t4-q2.md` (commit `290cce4`, pushed before these runs). The core is
the same as for Q1, with the default parameters (`I_WAIT=0`, `D_WAIT=0`).

Commits (`git log --format='%h %ad %s' -- notes/`):

```text
3dac581 Wed Dec 16 14:36:22 2026 +0800 Measure the hazard of T4 Q2
290cce4 Wed Dec 16 13:13:12 2026 +0800 Predict the hazard of T4 Q2
```

## Runs

```bash
cd 4-pipeline
for v in Stall Forward EarlyBranch; do
  make sim VARIANT=$v ELF=../build/sw/mycpu/rv32im_zicsr/alu-load.elf \
    SIM_ARGS="+retire-log=../build/q2-$v.log"
done
make sim VARIANT=Stall   ELF=../build/sw/mycpu/rv32im_zicsr/alu-load.elf SIM_ARGS="+trace=../build/q2-Stall.fst"
make sim VARIANT=Forward ELF=../build/sw/mycpu/rv32im_zicsr/alu-load.elf SIM_ARGS="+trace=../build/q2-Forward.fst"
```

Each run prints `alu-load: 100 loads through add a1, t1, t1, sum 700` and exits 0:

| | `Stall` | `Forward` | `EarlyBranch` |
|---|---:|---:|---:|
| whole program: cycles | 2039 | 1656 | 1447 |
| whole program: instret | 1069 | 1069 | 1069 |

## The retire log: one iteration in steady state

From the second iteration (the records are cut after the `mem=` field):

```text
Stall                                   Forward                                 EarlyBranch
pc=80000074 bnez t3,loop                pc=80000074 bnez t3,loop                pc=80000074 bnez t3,loop
idle 2                                  idle 2                                  idle 1
pc=80000060 add  a1,t1,t1  a1=80001d10  pc=80000060 add  a1,t1,t1               pc=80000060 add  a1,t1,t1
idle 2                                  pc=80000064 lw   s0,0(a1)  r:80001d10   pc=80000064 lw   s0,0(a1)
pc=80000064 lw   s0,0(a1)  r:80001d10   pc=80000068 addi t3,t3,-1               pc=80000068 addi t3,t3,-1
pc=80000068 addi t3,t3,-1               pc=8000006c nop                         pc=8000006c nop
pc=8000006c nop                         pc=80000070 add  t5,t5,s0               pc=80000070 add  t5,t5,s0
pc=80000070 add  t5,t5,s0               pc=80000074 bnez t3,loop                pc=80000074 bnez t3,loop
pc=80000074 bnez t3,loop                idle 2                                  idle 1
idle 2
```

The `lw` reads `80001d10` in every iteration: the address is correct on all three variants, the
forwarded one included.

## The `idle` lines over the whole loop, by instruction

The idle cycles in front of each record of the loop, counted over all 100 iterations (a script
reads the log: the `n` of each `idle n` line goes to the next record):

| record | `Stall` | `Forward` | `EarlyBranch` |
|---|---|---|---|
| `80000060 add a1` | 99 × 2, 1 × 0 | 99 × 2, 1 × 0 | 99 × 1, 1 × 0 |
| `80000064 lw s0` | **100 × 2** | 100 × 0 | 100 × 0 |
| `80000068` to `80000074` | 0 | 0 | 0 |
| cycles from the first `add a1` to the last `bnez`, both included | 998 | 798 | 699 |

## Prediction and measurement

| | predicted `Stall` / `Forward` / `EarlyBranch` | measured |
|---|---|---|
| stall cycles of the `lw`, per iteration | 2 / 0 / 0 | **2 / 0 / 0** |
| flush bubbles per taken `bnez` | 2 / 2 / 1 | **2 / 2 / 1** |
| cycles of one steady iteration | 10 / 8 / 7 | **10 / 8 / 7** |
| stall cycles, 100 iterations | 200 / 0 / 0 | **200 / 0 / 0** |
| flush bubbles, 99 taken branches | 198 / 198 / 99 | **198 / 198 / 99** |
| cycles of the loop | 998 / 798 / 699 | **998 / 798 / 699** |

Every number is as predicted. The first iteration has no `idle` before its `add a1`. It is
entered in sequence after `li t5,0`, and the operands it reads were written at distance 3 or
more. No other instruction of the loop waits on any variant.

## The waveform

Signals, in `build/q2-Stall.fst` and `build/q2-Forward.fst`:

- **Stage contents:** `io_obs_pipe_decode_pc`, `io_obs_pipe_execute_pc` and
  `io_obs_pipe_memory_pc` (with their `_valid`) hold the pc in ID, EX and MEM.
- **The stall:** `io_obs_pipe_loadUseStall`, which is `hazard.io.stall`.
- **The value that EX uses:** `cpu.ex_rs1_f.io_regValue` (from the register file),
  `cpu.ex_rs1_f.io_exMem_valid` with `_bits_rd` and `_bits_value` (EX/MEM), and
  `cpu.execute.io_rs1_data` (the operand that EX uses).
- The probes `io_obs_pipe_forwardA` and `_forwardB` are always 0, and the WB pc is not observed.
  `Probes.scala` says so: the operand selects sit inside the bootcamp's `Forward` module. That is
  why the forwarding is read from `ex_rs1_f` instead.

**`Stall`, first iteration** (one clock cycle is 2 time units in the FST; values at the rising edge
that ends each cycle; `-` is an invalid slot):

| time | ID | EX | MEM | `loadUseStall` | EX's rs1 operand |
|---:|---|---|---|---:|---|
| 3857 | `lw` (064) | `add` (060) | `li t5` | **1** | |
| 3859 | `lw` (064) | - (bubble) | `add` (060) | **1** | |
| 3861 | `lw` (064) | - | - | 0 | (`add` in WB writes `a1`, read through to ID) |
| 3863 | `addi` (068) | `lw` (064) | - | 0 | `80001d10` |

The `lw` stays in ID for three cycles: the two stall cycles, and its own cycle. In that third
cycle the `add` is in WB, and WB writes the register file through to ID in the same cycle. EX
then gets the address `80001d10` from the register file. Each stall cycle sends a bubble into EX
(`-`), and the bubbles are the two `idle` cycles before the `lw` in the retire log.

**`Forward`, first iteration:**

| time | ID | EX | MEM | `loadUseStall` | `ex_rs1_f`: register / EX/MEM / EX's operand |
|---:|---|---|---|---:|---|
| 3825 | `lw` (064) | `add` (060) | `li t5` | 0 | |
| 3827 | `addi` (068) | `lw` (064) | `add` (060) | 0 | `0` / valid, rd `b` (`a1`), `80001d10` / **`80001d10`** |

The `lw` leaves ID at once. In the cycle where it is in EX, the register file still holds the old
`a1` (`0`), because the `add` has not been written yet. EX/MEM holds the `add`'s result for rd
`x11` (`a1`), and the forwarding mux chooses it: EX's operand is `80001d10`. `EarlyBranch` does
the same, because it moves only branches and `jalr` to ID.

## Conclusion

The ALU-load (address) row is **2 / 0 / 0**, the same as ALU-ALU and ALU-store (data). A load's
address is an ALU operand that EX needs, and an ALU result is ready at the end of EX, so
EX/MEM forwarding covers distance 1. `Stall` has no forwarding and waits until the `add` reaches
WB: 2 cycles. Load-store (address) is 2 / 1 / 1 because there the producer is a load, whose
value exists only at the end of MEM.
