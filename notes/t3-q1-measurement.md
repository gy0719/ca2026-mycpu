# T3 Q1 measurement: where does the timer land?

The prediction in `notes/t3-q1.md` was pushed first at commit `639233a`, together with the
program `timerdiv` (`PERIOD` = 1777, one `divu` in each iteration of the checksum). The run is
of that commit (its stamp names `head=639233a`).

## Commands

```bash
cd ~/ca2026-mycpu/3-csr-trap
make -C ../software timerdiv ARCH=rv32im_zicsr
make sim ELF=../build/sw/mycpu/rv32im_zicsr/timerdiv.elf \
  SIM_ARGS="+retire-log=../build/t3-q1/timerdiv.log" > ../build/t3-q1/timerdiv.out
```

Output:

```text
checksum: 72d87b22
ticks: 6
wfi: 2 more ticks, woken at least twice
mie: 00000000, mip.MTIP: 1, bad causes: 0
perf: 6 of 8 ticks landed in the checksum
cycles=144166 instret=37550
```

The retire log has one line per record and one `idle <n>` line per run of cycles without a
record. Cycle numbers below count from 0, so that a record's cycle equals the `mtime` it would
read (`TICK_DIVISOR` = 1); for example `main` reads `mtime` = `0x36` = 54 in cycle 54:

```text
54: pc=800001c4 inst=0005a603 ... mem=r:0200bff8:4:00000036
```

## The six interrupts

`mtimecmp` is the `mtime` the previous read saw plus 1777: `main` read 54, and each handler
reads `mtime` at `8000013c` 39 cycles after its interrupt.

| tick | `mtime` read that set `mtimecmp` | `mtimecmp` = cycle of the interrupt | instruction preceded | predicted |
|---:|---|---:|---|---|
| 1 | 54 (`main`) | 1831 | `80000248 srli` | 1831, `srli` |
| 2 | 1870 | 3647 | `80000244 divu` | 3647, `divu` |
| 3 | 3686 | 5463 | `80000250 add` | 5463, `add` |
| 4 | 5502 | 7279 | `80000244 divu` | 7279, `divu` |
| 5 | 7318 | 9095 | `80000250 add` | 9095, `add` |
| 6 | 9134 | 10911 | `80000244 divu` | 10911, `divu` |

Every interrupt is taken in the cycle in which `mtime` reaches `mtimecmp` (latency 0), and all
six land where the prediction put them.

### Three interrupts in full

For each: the record before the interrupt, the interrupt record itself, the first record of the
handler, then the `mret` and the record of the instruction the interrupt preceded, which runs
after it. The lines are copied whole from `timerdiv.log`, with the cycle number in front.

**Tick 1**: `mtime` reached `mtimecmp` = 1831 in cycle 1831; preceded `80000248 srli a3,a5,0x9`.

```text
1830: pc=80000244 inst=02e7d633 next=80000248 rd=12 val=021ebc8c mem=- csr=- trap=- halt=0 mip=-
1831: pc=80000248 inst=00000000 next=80000044 rd=0 val=00000000 mem=- csr=- trap=80000007:00000000 halt=0 mip=00000080
1832: pc=80000044 inst=fc010113 next=80000048 rd=2 val=803fffb0 mem=- csr=- trap=- halt=0 mip=00000080
1899: pc=800000d0 inst=30200073 next=80000248 rd=0 val=00000000 mem=- csr=- trap=- halt=0 mip=-
1900: pc=80000248 inst=0097d693 next=8000024c rd=13 val=0029575c mem=- csr=- trap=- halt=0 mip=-
```

**Tick 2**: `mtime` reached `mtimecmp` = 3647 in cycle 3647; preceded `80000244 divu a2,a5,a4`,
whose division was in progress.

```text
3619: pc=80000240 inst=011787b3 next=80000244 rd=15 val=7aea0e33 mem=- csr=- trap=- halt=0 mip=-
3620: idle 27
3647: pc=80000244 inst=00000000 next=80000044 rd=0 val=00000000 mem=- csr=- trap=80000007:00000000 halt=0 mip=00000080
3648: pc=80000044 inst=fc010113 next=80000048 rd=2 val=803fffb0 mem=- csr=- trap=- halt=0 mip=00000080
3715: pc=800000d0 inst=30200073 next=80000244 rd=0 val=00000000 mem=- csr=- trap=- halt=0 mip=-
3716: idle 34
3750: pc=80000244 inst=02e7d633 next=80000248 rd=12 val=01936935 mem=- csr=- trap=- halt=0 mip=-
```

**Tick 3**: `mtime` reached `mtimecmp` = 5463 in cycle 5463; preceded `80000250 add a1,a2,a3`.

```text
5462: pc=8000024c inst=00b6c6b3 next=80000250 rd=13 val=a67cbed7 mem=- csr=- trap=- halt=0 mip=-
5463: pc=80000250 inst=00000000 next=80000044 rd=0 val=00000000 mem=- csr=- trap=80000007:00000000 halt=0 mip=00000080
5464: pc=80000044 inst=fc010113 next=80000048 rd=2 val=803fffb0 mem=- csr=- trap=- halt=0 mip=00000080
5531: pc=800000d0 inst=30200073 next=80000250 rd=0 val=00000000 mem=- csr=- trap=- halt=0 mip=-
5532: pc=80000250 inst=00d605b3 next=80000254 rd=11 val=a7d3d794 mem=- csr=- trap=- halt=0 mip=-
```

How to read an interrupt record:

| field | value | meaning |
|---|---|---|
| `pc` | `80000248` / `80000244` / `80000250` | the instruction the interrupt preceded: `mepc` |
| `inst` | `00000000` | that instruction did not execute |
| `next` | `80000044` | the handler, `trap_vector` (`mtvec`, direct mode) |
| `rd`, `val`, `mem`, `csr` | 0, 0, `-`, `-` | no register, memory or CSR written |
| `trap` | `80000007:00000000` | `mcause` = machine timer interrupt, `mtval` = 0 |
| `mip` | `00000080` | MTIP (bit 7) pending in that cycle |

In each case the `mret` (`next` = the same pc) returns to that instruction, and it runs then:
the `srli` and the `add` at once, the `divu` from the beginning (34 more idle cycles).

The table of predicted interrupts in `notes/t3-q1.md` gives the cycle and the pc of every one of
these interrupts, and its tick 2 record gives their form; the three measured records agree with
it in every field.

## The interrupt that landed on a division (tick 2)

```text
3613: pc=80000254 inst=fca71ce3 next=8000022c ...                 (bne of iteration 76)
3614: pc=8000022c inst=030787b3 next=80000230 ...                 (mul, iteration 77 begins)
3615: pc=80000230 inst=00170713 next=80000234 rd=14 val=0000004e  (i + 1 = 78)
 ...
3619: pc=80000240 inst=011787b3 next=80000244 ...
3620: idle 27                                                     (divu in progress)
3647: pc=80000244 inst=00000000 next=80000044 ... trap=80000007:00000000 ... mip=00000080
3648: pc=80000044 inst=fc010113 next=80000048 ...                 (handler)
 ...
3686: pc=8000013c inst=0005a603 ... mem=r:0200bff8:4:00000e66      (mtime = 3686)
 ...
3715: pc=800000d0 inst=30200073 next=80000244 ...                 (mret to the divu)
3716: idle 34                                                     (the division again)
3750: pc=80000244 inst=02e7d633 next=80000248 rd=12 val=01936935  (divu retires)
```

- The `divu` of iteration 77 started in cycle 3620 and had run **27 cycles** (3620–3646) when
  the interrupt came in cycle 3647. The interrupt killed it: those 27 cycles are lost, and no
  record of the `divu` appears.
- After the `mret` (cycle 3715), the `divu` started again from the beginning: **34 cycles**
  busy (3716–3749), and it retired in cycle 3750, as long as a division that nothing
  interrupted.
- Ticks 4 and 6 are the same with 29 lost cycles each (`idle 29` before cycles 7279 and 10911).

The prediction for tick 2 (start 3620, 27 lost, `mret` 3715, 34 cycles after it, retire 3750)
was exact.

## `cycles - instret` over the whole run

```text
144166 - 37550 = 106616
```

The idle runs of the log:

```text
   3030 idle 34
      2 idle 29
      1 idle 27
      1 idle 1761
      1 idle 1742
```

| event | evidence in the log | cycles | predicted |
|---|---|---:|---:|
| divisions of the checksum | 3000 `idle 34` followed by the `divu` at `80000244` | 102000 | 102000 |
| interrupted divisions | `idle 27`, `idle 29`, `idle 29` | 85 | 85 |
| `printf` divisions | the other 30 `idle 34` | 1020 | 1020 |
| WFI 1 | `idle 1761` before the `wfi` at `800002e4` retires in cycle 138839 | 1761 | 1761 |
| WFI 2 | `idle 1742` before the `wfi` retires in cycle 140654 | 1742 | 1742 |
| trap cycles | 8 records with `trap=80000007` | 8 | 8 |
| **total** | | **106616** | **106616** |

The log has 37558 records = 37550 instructions + 8 traps, so the 8 trap cycles are the only
cycles with a record but no retired instruction.

### The two WFI waits

```text
137062: pc=800002a4 ... mem=r:0200bff8:4:00021766   (mtime = 137062: mtimecmp = 138839)
137077: pc=800002e0 ...
137078: idle 1761                                   (wfi waits)
138839: pc=800002e4 inst=10500073 ...               (wfi retires: mtime reached mtimecmp)
138840: pc=800002e8 ... csr=300:00001888 ...        (csrs mstatus: MIE = 1)
138841: pc=800002ec inst=00000000 ... trap=80000007 (tick 7, taken before the csrc)
 ...
138911: pc=800002fc ...                             (bltu back to the wfi)
138912: idle 1742
140654: pc=800002e4 inst=10500073 ...               (wfi retires: tick 8 pending)
140656: pc=800002ec inst=00000000 ... trap=80000007 (tick 8)
```

MIE is clear while the `wfi` waits, so the `wfi` wakes on the pending and enabled interrupt and
retires; the interrupt is taken two cycles later, after the `csrs` sets MIE, before the `csrc`.

## Comparison

| quantity | predicted | measured |
|---|---:|---:|
| cycles | about 144166 | 144166 |
| instret | about 37550 | 37550 |
| cycles - instret | 106616 | 106616 |
| interrupt cycles | 1831, 3647, 5463, 7279, 9095, 10911 | same |
| interrupts on a division | ticks 2, 4, 6 | same |
| cycles lost | 27, 29, 29 | same |

Every predicted number was exact. The model holds because every instruction outside the
divider takes one cycle on this core, the CLINT answers in the cycle of the request, the
interrupt is taken in the cycle `mtime` reaches `mtimecmp`, and an interrupted division costs
exactly the cycles it had run plus a full division after the `mret`.
