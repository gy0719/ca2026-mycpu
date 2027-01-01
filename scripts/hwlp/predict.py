#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Predict the cycles of a retire log's counted regions, with hardware loops or without.

    predict.py <retire log> <variant> <transform> [--measured OUTPUT]
               [--eligible CSV --workload W --region N]

variant     Stall, Forward or EarlyBranch of T4 (no wait states, DIV_LATENCY=34),
            or CV32E40P, whose counts are analytic (docs/hwlp/model.md)
transform   identity   the records as they are
            hwlp       each hardware loop has one setup instruction per entry,
                       and the removable instructions are gone: the backward
                       branch and the addi that counts

The records are re-timed with the rules of docs/hwlp/model.md; the cycles in the
log are not used. Without --eligible the log is that of hwlp-kern-plain: six
regions, one per kernel, in which a bnez on t6 closes loop 0 and one on t5 loop 1.
The output is one CSV row per kernel.

With --eligible (results/hwlp/eligible.csv, from profile.py), region N of a
benchmark is re-timed with its eligible loops converted one after another, inner
loops first, and the output is one row per loop with the cycles that it saves.

--measured names the console output of the run that wrote the log. With the
transform identity, every count must then equal the program's own "perf: hpm"
line of the region, or the script exits 1.
"""

import argparse
import csv
import re
import sys
from collections import namedtuple

from profile import decode

VARIANTS = ("Stall", "Forward", "EarlyBranch")
KERNELS = ("copy", "dot", "fir", "matmul", "crc", "short")  # the order of main.c
HARDWARE_COUNTERS = {31: 0, 30: 1}  # t6 counts loop 0, t5 loop 1
DIV_LATENCY = 34
COUNTS = "instret hpm1 hpm2 hpm4 hpm5 hpm8 cycles".split()
MASK = 0xFFFFFFFF

# What the timing needs of an instruction. late: its result exists only in MEM;
# early: EarlyBranch needs its operands in ID; serial: it waits in ID for every
# older instruction, and every younger one for it; refetch: "" or where it makes
# the fetch unit start again even if it does not jump ("ID", "MEM").
Shape = namedtuple("Shape", "kind rd rs1 rs2 late early serial refetch")
Record = namedtuple("Record", "pc shape taken divide")
Counts = namedtuple("Counts", COUNTS)
# removed: the pcs of the instructions that the hardware loop replaces
HwLoop = namedtuple("HwLoop", "start branch removed")

SETUP = Shape("setup", 0, 0, 0, False, False, True, "MEM")
NOP = Shape("op", 0, 0, 0, False, False, False, "")


def fail(message):
    sys.exit(f"predict: {message}")


def shape_of(word):
    i = decode(word)
    if i.kind in ("illegal", "trap"):
        fail(f"no timing rule for the instruction {word:08x}")
    serial = i.kind in ("system", "mret") and word & 0x707F != 0x000F  # not a plain fence
    refetch = "MEM" if i.kind == "mret" else "ID" if word & 0x707F == 0x100F else ""
    return Shape(
        i.kind, i.rd, i.rs1, i.rs2, i.name in ("load", "csr", "csri"), i.kind in ("branch", "jalr"), serial, refetch
    )


def divide_cycles(word, a, b):
    """How many bubbles the divider makes."""
    if word & 0x7F != 0x33 or word >> 25 != 1 or word >> 14 & 1 == 0:
        return 0
    overflow = word >> 12 & 1 == 0 and a == 0x80000000 and b == MASK
    return 1 if b == 0 or overflow else DIV_LATENCY


def read_regions(path, only=None):
    """The records of every counted region (or of region `only`, from 1), and the
    instruction word of each pc in them."""
    regions, words, shapes = [], {}, {}
    regs, counting, number = [0] * 32, False, 0
    with open(path) as log:
        for line in log:
            if line[0] != "p":
                continue
            f = line.split()
            word = int(f[1][5:], 16)
            if counting:
                pc = int(f[0][3:], 16)
                if f[7] != "trap=-":
                    fail(f"a trap at pc {pc:08x}, which the model does not time")
                shape = shapes.get(word)
                if shape is None:
                    shape = shapes[word] = shape_of(word)
                taken = shape.kind in ("jal", "jalr") or shape.kind == "branch" and int(f[2][5:], 16) != pc + 4
                divide = divide_cycles(word, regs[shape.rs1], regs[shape.rs2]) if word & 0x7F == 0x33 else 0
                words[pc] = word
                regions[-1].append(Record(pc, shape, taken, divide))
            rd = int(f[3][3:])
            if rd:
                regs[rd] = int(f[4][4:], 16)
            if f[6].startswith("csr=320:"):
                enables = int(f[6][8:], 16) == 0
                if enables:
                    number += 1
                    counting = only in (None, number)
                    if counting:
                        regions.append([])
                elif counting:
                    counting = False
                    if only is not None:
                        break
    if counting or not regions:
        fail(f"{path} has no complete region" + (f" {only}" if only else ""))
    return regions, words


def retime(records, variant):
    """The counts of a region on T4. Cycle numbers start at the commit of the CSR
    write that enables the counters, which is not in the region.

    An instruction leaves ID in cycle `leave`, is in EX in the next one, and
    commits in MEM in cycle `commit` = leave + 2 (+ the divider's bubbles). The
    cycles of ID from `first` to `leave` - 1 each send a bubble to MEM, charged to
    the reason the core gives it.
    """
    no_forwarding, in_id = variant == "Stall", variant == "EarlyBranch"
    after_taken = 2 if in_id else 3
    written, late = [-9] * 32, [False] * 32  # the commit of each register's last writer
    commit, arrival, behind_serial = 0, -1, True
    taken_count = divider = stalls = flushes = other = 0
    for _, (_, rd, rs1, rs2, is_late, is_early, serial, refetch), taken, divide in records:
        first = commit - 1  # one cycle behind the older instruction
        ready = first
        for r in (rs1, rs2):
            if r == 0:
                continue
            if no_forwarding:
                need = written[r] + 1
            elif in_id and is_early:
                need = written[r] + late[r]
            elif late[r]:
                need = written[r]
            else:
                continue
            if need > ready:
                ready = need
        leave = first
        if arrival > leave:
            flushes += arrival - leave
            leave = arrival
        if (serial or behind_serial) and commit + 1 > leave:
            other += commit + 1 - leave
            leave = commit + 1
        if ready > leave:
            stalls += ready - leave
            leave = ready
        divider += divide
        commit = leave + 2 + divide
        if rd:
            written[rd], late[rd] = commit, is_late
        behind_serial = serial
        if taken:
            taken_count += 1
            arrival = leave + after_taken
        elif refetch:
            arrival = commit + 2 if refetch == "MEM" else leave + 2
        else:
            arrival = leave + 1
    if commit != len(records) + divider + stalls + flushes + other:
        fail("a cycle without an event")
    return Counts(len(records), divider, taken_count, stalls, flushes, other, commit)


def time_cv32e40p(records):
    """(instructions, cycles) on CV32E40P, without an empty marker pair: from the
    return of bench_mark_start to the call of bench_mark_stop. Analytic, from the
    cycle table and the hazards of its manual (pipeline.rst)."""
    stop = max(n for n, r in enumerate(records) if r.shape.kind == "jal")
    records = records[1:stop]
    cycles, previous = 0, NOP
    for _, shape, taken, divide in records:
        if divide or shape.serial and shape.kind != "setup":
            fail("no CV32E40P timing rule for a division or a CSR instruction")
        cycles += 1
        if taken:
            cycles += 2 if shape.kind == "branch" else 1
        uses_previous = previous.rd != 0 and previous.rd in (shape.rs1, shape.rs2)
        if uses_previous and (previous.late or shape.kind == "jalr"):
            cycles += 1
        previous = shape
    return len(records), cycles


def convert(records, loops, nops=None):
    """The records with these loops in hardware: what a loop replaces is gone, and
    one setup instruction stands in front of the first iteration of each entry.
    `nops` maps the branch of an inner loop to the nops behind its last iteration."""
    removed = set().union(*(loop.removed for loop in loops))
    starts = {}
    for loop in sorted(loops, key=lambda x: x.start - x.branch):  # an outer loop first
        starts.setdefault(loop.start, []).append(loop)
    nops = nops or {}
    out, previous = [], 0
    for record in records:
        pc = record.pc
        for loop in starts.get(pc, ()):
            if not loop.start <= previous <= loop.branch:
                out.append(Record(pc, SETUP, False, 0))
        if pc not in removed:
            out.append(record)
        if pc in nops and not record.taken:
            out += [Record(pc, NOP, False, 0)] * nops[pc]
        previous = pc
    return out


def kernel_loops(words):
    """The loops of hwlp-kern-plain that hwlp-kern has in hardware. Each replaces
    the addi and the bnez behind the body; the li in front of it stays, and the
    setup instruction reads the count from its register."""
    loops = []
    for pc, word in words.items():
        i = decode(word)
        if i.name == "bne" and i.rs2 == 0 and i.rs1 in HARDWARE_COUNTERS and i.imm < 0:
            start, counter = pc + i.imm, i.rs1
            li, addi = decode(words.get(start - 4, 0)), decode(words[pc - 4])
            if (li.name, li.rd, li.rs1) != ("addi", counter, 0) or (
                (addi.name, addi.rd, addi.rs1, addi.imm) != ("addi", counter, counter, -1)
            ):
                fail(f"the loop at {start:08x} is not a plain loop of the kernel suite")
            loops.append(HwLoop(start, pc, {pc - 4, pc}))
    return loops


def eligible_loops(path, variant, workload, words):
    """The eligible loops of a benchmark, inner ones first."""
    loops = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            if (row["variant"], row["workload"]) != (variant, workload):
                continue
            start, branch = int(row["start"], 16), int(row["branch"], 16)
            removed = {branch}
            if row["removable"] == "2":
                regs = {decode(words[branch]).rs1, decode(words[branch]).rs2} - {0}
                writes = [pc for pc in range(start, branch, 4) if pc in words and decode(words[pc]).rd in regs]
                if len(writes) != 1:
                    fail(f"the loop at {start:08x} has no single induction addi")
                removed.add(writes[0])
            loops.append(HwLoop(start, branch, removed))
    return sorted(loops, key=lambda x: (x.branch - x.start, x.start))


def missing_nops(loop, loops):
    """CV32E40P wants the end of an outer loop at least 8 bytes behind that of the
    inner one: the nops that the outer `loop` needs, by the inner loop's branch."""
    nops = {}
    for inner in loops:
        if inner is not loop and loop.start <= inner.start and inner.branch < loop.branch:
            left = sum(pc not in loop.removed for pc in range(inner.branch + 4, loop.branch + 4, 4))
            if left < 2:
                nops[inner.branch] = 2 - left
    return nops


def check_measured(path, first, measured):
    """Compare with the "perf: hpm" lines, from region `first` (from 1) on."""
    with open(path) as f:
        lines = re.findall(r"^perf: hpm cycles=(\d+) instret=(\d+) events=([\d,]+)$", f.read(), re.M)
    lines = lines[first - 1 :]
    if len(lines) < len(measured):
        fail(f"{path} has too few perf: hpm lines")
    wrong = 0
    for (name, counts), (cycles, instret, events) in zip(measured, lines):
        e = [int(x) for x in events.split(",")]
        want = Counts(int(instret), e[0], e[1], e[3], e[4], e[7], int(cycles))
        for field, a, b in zip(COUNTS, counts, want):
            if a != b:
                print(f"predict: {name}: {field} is {a}, but the core counted {b}", file=sys.stderr)
                wrong += 1
        if e[5] or e[6]:
            fail(f"{name}: the run has wait states")
    if wrong:
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Re-time the counted regions of a T4 retire log.")
    parser.add_argument("log")
    parser.add_argument("variant", choices=(*VARIANTS, "CV32E40P"))
    parser.add_argument("transform", choices=("identity", "hwlp"))
    parser.add_argument("--measured", help="the console output of the run, to check identity against")
    parser.add_argument("--eligible", help="results/hwlp/eligible.csv: convert a benchmark's loops")
    parser.add_argument("--workload")
    parser.add_argument("--region", type=int)
    args = parser.parse_args()
    if args.measured and (args.transform != "identity" or args.variant == "CV32E40P"):
        parser.error("--measured goes with the transform identity of a T4 variant")
    out = csv.writer(sys.stdout, lineterminator="\n")

    if args.eligible:
        if not (args.workload and args.region) or args.variant == "CV32E40P":
            parser.error("--eligible needs --workload, --region and a T4 variant")
        (records,), words = read_regions(args.log, args.region)
        before = retime(records, args.variant)
        if args.measured:
            check_measured(args.measured, args.region, [(args.workload, before)])
        if args.transform == "identity":
            out.writerow(before)
            return
        loops = eligible_loops(args.eligible, args.variant, args.workload, words)
        for n, loop in enumerate(loops):
            converted = loops[: n + 1]
            after = retime(convert(records, converted), args.variant)
            nops, cost = missing_nops(loop, converted), 0
            if nops:
                cost = retime(convert(records, converted, nops), args.variant).cycles - after.cycles
            out.writerow([f"{loop.start:08x}", f"{loop.branch:08x}", before.cycles - after.cycles, cost])
            before = after
        return

    regions, words = read_regions(args.log)
    if len(regions) != len(KERNELS):
        fail(f"{args.log} has {len(regions)} regions, not {len(KERNELS)}")
    loops = kernel_loops(words)
    results = []
    for kernel, records in zip(KERNELS, regions):
        if args.transform == "hwlp":
            records = convert(records, loops)
        if args.variant == "CV32E40P":
            instret, cycles = time_cv32e40p(records)
            results.append((kernel, (instret, "", "", "", "", "", cycles)))
        else:
            results.append((kernel, retime(records, args.variant)))
    if args.measured:
        check_measured(args.measured, 1, results)
    for kernel, counts in results:
        out.writerow([kernel, *counts])


if __name__ == "__main__":
    main()
