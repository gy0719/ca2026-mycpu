# T3 Q3 measurement: counters around my own code

The prediction in `notes/t3-q3.md` was pushed first at commit `d20352d`, together with the
program `divcount`. Both runs are of that commit: the first as committed (stamp `head=d20352d`),
the second with the two strings of the final `asm` block swapped in the working tree (stamp
`head=d20352d+`, the `+` marking that one uncommitted change). The swap was undone after the run.

## Commands

```bash
cd ~/ca2026-mycpu/3-csr-trap
make -C ../software divcount ARCH=rv32im_zicsr
make sim ELF=../build/sw/mycpu/rv32im_zicsr/divcount.elf \
  SIM_ARGS="+retire-log=../build/t3-q3/normal.log" > ../build/t3-q3/normal.out

# swap "csrw mcountinhibit, %1\n" and "csrr %0, mcycle\n" in software/programs/divcount/main.c
make -C ../software divcount ARCH=rv32im_zicsr
make sim ELF=../build/sw/mycpu/rv32im_zicsr/divcount.elf \
  SIM_ARGS="+retire-log=../build/t3-q3/late.log" > ../build/t3-q3/late.out
# undo the swap, rebuild
```

## Run 1: the program as committed

```text
divcount: e6e6e6dc
perf: mcycle 480
perf: minstret 72
perf: event 1 (divider busy) 408
perf: event 2 (taken branch or jump) 13
perf: event 3 (trap taken) 0
perf: event 4 (load-use stall) 0
perf: event 5 (flush bubble) 0
perf: event 6 (I-side wait) 0
perf: event 7 (D-side wait) 0
perf: event 8 (other) 0
partition: mcycle - minstret equals the sum of events 1, 4, 5, 6, 7, 8
cycles=12119 instret=10079
```

| counter | predicted | measured |
|---|---:|---:|
| `mcycle` | 480 | 480 |
| `minstret` | 72 | 72 |
| event 1 (divider busy) | 408 | 408 |
| event 2 (taken branch or jump) | 13 | 13 |
| events 3–8 | 0 | 0 |
| partition | holds, exit 0 | holds, exit 0 |

### The retire log of the measured region

The log has one line per retired instruction and one `idle <n>` line per run of cycles without
a retirement. The release, the first iteration, the last iteration and the freeze (lines copied
whole from `normal.log`; `...` stands for iterations 2–11):

```text
pc=80000128 inst=32079073 next=8000012c rd=0 val=00000000 mem=- csr=320:00000000 trap=- halt=0 mip=-
pc=8000012c inst=800027b7 next=80000130 rd=15 val=80002000 mem=- csr=- trap=- halt=0 mip=-
pc=80000130 inst=fcc7a503 next=80000134 rd=10 val=0000000c mem=r:80001fcc:4:0000000c csr=- trap=- halt=0 mip=-
pc=80000134 inst=f11ff0ef next=80000044 rd=1 val=80000138 mem=- csr=- trap=- halt=0 mip=-
pc=80000044 inst=02050863 next=80000048 rd=0 val=00000000 mem=- csr=- trap=- halt=0 mip=-
pc=80000048 inst=5a5a6637 next=8000004c rd=12 val=5a5a6000 mem=- csr=- trap=- halt=0 mip=-
pc=8000004c inst=a5a60613 next=80000050 rd=12 val=5a5a5a5a mem=- csr=- trap=- halt=0 mip=-
pc=80000050 inst=00100793 next=80000054 rd=15 val=00000001 mem=- csr=- trap=- halt=0 mip=-
pc=80000054 inst=00000693 next=80000058 rd=13 val=00000000 mem=- csr=- trap=- halt=0 mip=-
pc=80000058 inst=00c68733 next=8000005c rd=14 val=5a5a5a5a mem=- csr=- trap=- halt=0 mip=-
idle 34
pc=8000005c inst=02f75733 next=80000060 rd=14 val=5a5a5a5a mem=- csr=- trap=- halt=0 mip=-
pc=80000060 inst=00178793 next=80000064 rd=15 val=00000002 mem=- csr=- trap=- halt=0 mip=-
pc=80000064 inst=00e686b3 next=80000068 rd=13 val=5a5a5a5a mem=- csr=- trap=- halt=0 mip=-
pc=80000068 inst=fef578e3 next=80000058 rd=0 val=00000000 mem=- csr=- trap=- halt=0 mip=-
...
idle 34
pc=8000005c inst=02f75733 next=80000060 rd=14 val=05050504 mem=- csr=- trap=- halt=0 mip=-
pc=80000060 inst=00178793 next=80000064 rd=15 val=0000000d mem=- csr=- trap=- halt=0 mip=-
pc=80000064 inst=00e686b3 next=80000068 rd=13 val=e6e6e6dc mem=- csr=- trap=- halt=0 mip=-
pc=80000068 inst=fef578e3 next=8000006c rd=0 val=00000000 mem=- csr=- trap=- halt=0 mip=-
pc=8000006c inst=00068513 next=80000070 rd=10 val=e6e6e6dc mem=- csr=- trap=- halt=0 mip=-
pc=80000070 inst=00008067 next=80000138 rd=0 val=00000000 mem=- csr=- trap=- halt=0 mip=-
pc=80000138 inst=00050593 next=8000013c rd=11 val=e6e6e6dc mem=- csr=- trap=- halt=0 mip=-
pc=8000013c inst=32049073 next=80000140 rd=0 val=00000000 mem=- csr=320:000007fd trap=- halt=0 mip=-
pc=80000140 inst=b00029f3 next=80000144 rd=19 val=000001e0 mem=- csr=- trap=- halt=0 mip=-
```

Counted from the log, from `8000012c` (first counted) to `8000013c` (the freeze), inclusive:

- **72 records**: `minstret` = 72. The release at `80000128` is outside (it writes
  `mcountinhibit` = 0, but the old value, all inhibited, decides for it); the freeze at
  `8000013c` is inside (it writes `0x7fd`, but the old value 0 decides for it).
- **12 `idle 34` lines, 408 cycles**: every one directly before a `divu` record, so all 408 are
  divider-busy cycles (event 1), and no other cycle is without a record.
- `mcycle` = 72 + 408 = 480, and the `csrr` at `80000140` reads `0x1e0` = 480 from the frozen
  counter.
- **13 records whose `next` is not `pc + 4`**: 11 times `80000068 bgeu` -> `80000058`, once
  `80000134 jal` -> `80000044`, once `80000070 ret` -> `80000138` (event 2 = 13). The `beqz` at
  `80000044` and the 12th `bgeu` fall through.
- `trap=-` in every record: no trap (event 3 = 0).

## Run 2: the freeze moved one instruction later

The swapped build changes only the two instructions at `8000013c` and `80000140`:

```text
8000013c:  csrr  s3,mcycle
80000140:  csrw  mcountinhibit,s1
```

Output:

```text
divcount: e6e6e6dc
perf: mcycle 479
perf: minstret 73
perf: event 1 (divider busy) 408
perf: event 2 (taken branch or jump) 13
perf: event 3 (trap taken) 0
perf: event 4 (load-use stall) 0
perf: event 5 (flush bubble) 0
perf: event 6 (I-side wait) 0
perf: event 7 (D-side wait) 0
perf: event 8 (other) 0
partition: mcycle - minstret differs from the sum of events 1, 4, 5, 6, 7, 8
cycles=12226 instret=10186
```

The program exits with 1, as predicted, so `make sim` ends with `Error 1`.

| counter | predicted | measured |
|---|---:|---:|
| `mcycle` (printed) | 479 | 479 |
| `minstret` | 73 | 73 |
| event 1 (divider busy) | 408 | 408 |
| event 2 (taken branch or jump) | 13 | 13 |
| events 3–8 | 0 | 0 |
| partition | 479 - 73 = 406 ≠ 408, exit 1 | differs, exit 1 |

The end of the region in `late.log`:

```text
pc=80000138 inst=00050593 next=8000013c rd=11 val=e6e6e6dc mem=- csr=- trap=- halt=0 mip=-
pc=8000013c inst=b00029f3 next=80000140 rd=19 val=000001df mem=- csr=- trap=- halt=0 mip=-
pc=80000140 inst=32049073 next=80000144 rd=0 val=00000000 mem=- csr=320:000007fd trap=- halt=0 mip=-
pc=80000144 inst=b02027f3 next=80000148 rd=15 val=00000049 mem=- csr=- trap=- halt=0 mip=-
```

- The `csrr` at `8000013c` reads `0x1df` = 479: the value **before** its own cycle (the 71
  records from `8000012c` to `80000138` plus 408 idle cycles). Its own cycle and the freeze's
  cycle are counted afterwards, but nobody reads `mcycle` again.
- The `csrr minstret` at `80000144` reads `0x49` = 73 (in run 1 the same instruction reads
  `0x48` = 72): the `csrr mcycle` retired while nothing was inhibited, so it is one more retired
  instruction, and the freeze is counted as before.
- Events 1 and 2 do not change: the instruction that moved into the region is neither a
  division nor a branch.

## Conclusion

Every value in both runs is the predicted one. In run 1 the identity
`mcycle - minstret = event 1 + events 4–8` holds exactly (480 - 72 = 408). In run 2 it fails by
2 because `mcycle` was sampled before the freeze, while the other counters were read after it;
the counters themselves behave correctly, and the printed values are just not a snapshot of
one moment. `minstret` = 73 includes two instructions, the `csrr mcycle` and the freeze, whose
cycles the printed `mcycle` = 479 does not include, so the gap is 2. (By the same rule the
register goes on to 481 after the read, and 481 - 73 = 408; no instruction reads that value, so
it is inferred, not measured.) Freezing first and then reading, as `perf` does and as the
committed program does, gives a consistent set.
