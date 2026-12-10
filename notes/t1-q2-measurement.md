# T1 Q2 measurement: smaller RAM

The prediction was pushed first in commit `e1ae009`.

## Original run

I built the model and ran the program with:

```bash
cd ~/ca2026-mycpu/1-single-cycle
make verilator RAM_BYTES=262144
make sim RAM_BYTES=262144 \
  ELF=../build/sw/mycpu/rv32i/quicksort.elf \
  SIM_ARGS="+retire-log=q2.log"
```

The model generation confirmed that the run used prediction commit
`e1ae009ed8`.  The simulator reported:

```text
sim: halted: cause=5 (bad-address) pc=0x80000194 cycles=820 instret=819
make: *** [../sim/task.mk:184: sim] Error 69
```

The simulator's exit code was therefore `69`, not a normal program exit.

## What the retire log shows

The last instruction record in `q2.log` is:

```text
pc=80000194 inst=00912a23 next=80000194 rd=0 val=00000000 mem=- trap=- halt=5 mip=-
idle 1
end cycles=820 instret=819 halt=5
```

`0x00912a23` is `sw s1,20(sp)`.  The log shows `mem=-` because this is the
instruction that halts the core: it does not complete a memory access or change
state.  Its address is derived from the preceding `main` prologue:

```text
addi sp, sp, -32       sp = 0x80400000 - 32 = 0x803fffe0
sw   s1, 20(sp)        address = 0x803fffe0 + 20 = 0x803ffff4
```

This agrees with the prediction.  The one `idle` cycle is the final halt-drain
cycle; there are 819 retired instructions in 820 cycles.

## How the bad address becomes exit code 69

The request address `0x803ffff4` is outside the actual RAM window
`[0x80000000, 0x80040000)`.  It is also outside the UART and SimCtrl windows.
Therefore `DataBus` selects no device and takes its unmapped-address path:

```text
core.resp.valid = core.req.valid
core.resp.bits.error = true
```

`MemoryAccess` sees a valid response with `error = 1`, so `memory.io.fault` is
true.  In `CPU.haltCause`, the memory stage maps that fault to
`HaltCause.BadAddress`.  The CPU retires a halt record with cause `5` and stops
before reaching the normal store to SimCtrl `EXIT`.

The simulator maps a T1 halt to `64 + cause`, so the harness exit code is
`64 + 5 = 69`.  This is a simulator-reported bad-address halt, not the return
value from `main`.

## Software-only fix

The smallest fix is to link the program for the RAM that the model actually
provides.  I made a private copy of `software/runtime/link.ld` and changed only
the `MEMORY` entry from `LENGTH = 4M` to `LENGTH = 256K`.  The resulting image
was built in a separate directory with:

```bash
make -C ../software quicksort BUILD=../build/q2-fixed \
  LDFLAGS="-march=rv32i -mabi=ilp32 -nostdlib -static \
  -T /home/young/q2-link-256k.ld -Wl,--no-warn-rwx-segments"
make sim RAM_BYTES=262144 \
  ELF=../build/q2-fixed/sw/mycpu/rv32i/quicksort.elf \
  SIM_ARGS="+retire-log=q2-fixed.log"
```

With this linker script, `__stack_top` is `0x80040000`, so the first stack
store is at `0x8003fff4`, inside RAM.  The fixed image completed successfully:

```text
n=200 min=-8376441 max=8366059
sorted=1 checksum=0xbbb77bac
cycles=31237 instret=31237
```

No RTL was changed.  The original prediction file remains unchanged.
