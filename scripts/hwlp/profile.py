#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Profile the loops of one counted region of a T4 retire log.

    profile.py <retire log> <elf> <region> [--out CSV]
               [--baseline T4_CSV --variant V --workload W] [--share]

A region starts at the record after the `csrw mcountinhibit` that enables the
counters and ends with the record of the one that inhibits them; regions are
numbered from 1 in the order of the log. The cycles of a record are its own
plus the idle cycles before it.

A loop is a static backward conditional branch; its body runs from the target
to the branch. The CSV has one row per loop whose branch executes in the
region. A loop is eligible for a hardware loop when every rule below holds;
`reason` names the first that fails:

  control transfer in body    a branch, jump or trap other than the backward
                              branch of an eligible loop nested in the body
  system instruction in body  fence, fence.i, mret, wfi or a CSR instruction
  not a counted loop          the branch does not compare a register changed
                              only by one addi with one the body never writes
  trip count not proven       an observed entry has no finite positive count
  body too short              fewer than 3 instructions remain
  entry not at start          an entry arrives behind the first instruction
  third level                 two eligible levels are nested in the body
  liveness not proven         the counter is not read in the body, but may be
                              read after the loop

With --baseline, the records, cycles and taken transfers of the region must
equal hpm_instret, hpm_cycles and hpm2 of that row, or the script exits 1.
"""

import argparse
import csv
import struct
import sys
from bisect import bisect_right
from collections import Counter, namedtuple
from functools import cache

MASK = 0xFFFFFFFF
MCOUNTINHIBIT = "320"
MIN_BODY = 3
COLUMNS = (
    "start branch function body entries visits executions taken cycles "
    "eligible reason removable"
).split()

# kind: branch, jal, jalr, trap (ecall, ebreak), mret, system (fence, wfi, CSR),
# op (anything else), illegal
Inst = namedtuple("Inst", "kind name rd rs1 rs2 imm")


def fail(message):
    sys.exit(f"profile: {message}")


def sext(value, bits):
    return (value & ((1 << bits) - 1)) - ((value >> (bits - 1) & 1) << bits)


def decode(w):
    """RV32IM_Zicsr: what the analysis needs. Unused registers read as x0."""
    op, f3 = w & 0x7F, w >> 12 & 7
    rd, rs1, rs2 = w >> 7 & 31, w >> 15 & 31, w >> 20 & 31
    if op == 0x63 and f3 not in (2, 3):
        imm = (w >> 31) << 12 | (w >> 7 & 1) << 11 | (w >> 25 & 63) << 5 | (w >> 8 & 15) << 1
        name = {0: "beq", 1: "bne", 4: "blt", 5: "bge", 6: "bltu", 7: "bgeu"}[f3]
        return Inst("branch", name, 0, rs1, rs2, sext(imm, 13))
    if op == 0x6F:
        imm = (w >> 31) << 20 | (w >> 12 & 255) << 12 | (w >> 20 & 1) << 11 | (w >> 21 & 1023) << 1
        return Inst("jal", "jal", rd, 0, 0, sext(imm, 21))
    if op == 0x67 and f3 == 0:
        return Inst("jalr", "jalr", rd, rs1, 0, sext(w >> 20, 12))
    if op == 0x37:
        return Inst("op", "lui", rd, 0, 0, w & 0xFFFFF000)
    if op == 0x17:
        return Inst("op", "auipc", rd, 0, 0, w & 0xFFFFF000)
    if op == 0x03:
        return Inst("op", "load", rd, rs1, 0, sext(w >> 20, 12))
    if op == 0x23:
        return Inst("op", "store", 0, rs1, rs2, 0)
    if op == 0x13:
        return Inst("op", "addi" if f3 == 0 else "alui", rd, rs1, 0, sext(w >> 20, 12))
    if op == 0x33:
        return Inst("op", "alu", rd, rs1, rs2, 0)
    if op == 0x0F:
        return Inst("system", "fence", 0, 0, 0, 0)
    if op == 0x73:
        if f3 in (1, 2, 3):
            return Inst("system", "csr", rd, rs1, 0, 0)
        if f3 in (5, 6, 7):
            return Inst("system", "csri", rd, 0, 0, 0)
        if w == 0x10500073:
            return Inst("system", "wfi", 0, 0, 0, 0)
        if w == 0x30200073:
            return Inst("mret", "mret", 0, 0, 0, 0)
        if w in (0x00000073, 0x00100073):
            return Inst("trap", "ecall" if w == 0x73 else "ebreak", 0, 0, 0, 0)
    return Inst("illegal", "illegal", 0, 0, 0, 0)


class Program:
    """The code of an ELF, its symbols, and its control flow between functions."""

    def __init__(self, path):
        with open(path, "rb") as f:
            data = f.read()
        if data[:6] != b"\x7fELF\x01\x01":
            fail(f"{path} is not a little-endian ELF32 file")
        shoff = struct.unpack_from("<I", data, 32)[0]
        shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 46)
        sections = [struct.unpack_from("<10I", data, shoff + i * shentsize) for i in range(shnum)]
        self.words, self.code, self.data_words = {}, {}, set()
        self.labels = {}  # name -> (address, size) of each symbol in the code
        self.unloaded = {}  # name -> bytes of each section outside the image
        symbols = {}
        for name, kind, flags, addr, off, size, link, _, _, entsize in sections:
            if kind == 1 and flags & 2:  # PROGBITS, ALLOC
                for i in range(0, size & ~3, 4):
                    word = struct.unpack_from("<I", data, off + i)[0]
                    if flags & 4:  # EXECINSTR
                        self.words[addr + i] = word
                        self.code[addr + i] = decode(word)
                    else:
                        self.data_words.add(word)
            elif kind == 1:
                name += sections[shstrndx][4]
                self.unloaded[data[name : data.index(b"\0", name)].decode()] = data[off : off + size]
            elif kind == 2:  # SYMTAB
                strings = sections[link][4]
                for i in range(off, off + size, entsize):
                    name, value, length, info, _, shndx = struct.unpack_from("<IIIBBH", data, i)
                    if not 0 < shndx < shnum or not sections[shndx][2] & 4:
                        continue
                    text = data[strings + name : data.index(b"\0", strings + name)].decode()
                    if info & 15 in (0, 2) and text and text[0] not in "$.":
                        self.labels[text] = (value, length)
                        # a function's name goes before a label at its address
                        if value not in symbols or info & 15 == 2:
                            symbols[value] = text
        self.symbols = symbols
        self.starts = sorted(symbols)
        self._link()

    def owner(self, pc):
        """The address of the symbol that contains pc."""
        i = bisect_right(self.starts, pc)
        return self.starts[i - 1] if i else None

    def _link(self):
        """Who calls, and who jumps into, each function."""
        self.call_sites, self.jumps_in = {}, {}
        self.indirect_calls = []
        self.calls = {}  # pc of a call -> its target, or None for an indirect one
        self.address_taken = set(self.starts) & self.data_words
        before = {}  # the instruction before, for auipc/lui pairs
        for pc in sorted(self.code):
            i = self.code[pc]
            pair = before.get("i")
            base = None
            if pair and before["pc"] == pc - 4 and pair.name in ("auipc", "lui") and pair.rd == i.rs1:
                base = (pair.imm + (pc - 4 if pair.name == "auipc" else 0)) & MASK
            before = {"i": i, "pc": pc}
            if i.name == "addi" and base is not None:
                self.address_taken |= {base + i.imm & MASK} & set(self.starts)
            if i.kind in ("jal", "jalr") and i.rd != 0:
                target = pc + i.imm if i.kind == "jal" else None if base is None else base + i.imm & MASK
                self.calls[pc] = target
                if target is None:
                    self.indirect_calls.append(pc)
                else:
                    self.call_sites.setdefault(self.owner(target), []).append(pc)
                continue
            for target in self.flow(pc) or ():
                if self.owner(target) != self.owner(pc):
                    self.jumps_in.setdefault(self.owner(target), set()).add(self.owner(pc))

    def flow(self, pc):
        """The next pcs of an instruction that is not a call; () for a return,
        None when they are not known."""
        i = self.code.get(pc)
        if i is None or i.kind in ("illegal", "mret", "trap"):
            return None
        if i.kind == "branch":
            return (pc + 4, pc + i.imm)
        if i.kind == "jal":
            return (pc + i.imm,)
        if i.kind == "jalr":
            return () if (i.rs1, i.imm) == (1, 0) else None
        return (pc + 4,)

    def return_sites(self, function):
        """Where a return from this function can go."""
        sites, seen, work = set(), set(), [function]
        while work:
            f = work.pop()
            if f in seen:
                continue
            seen.add(f)
            sites |= {pc + 4 for pc in self.call_sites.get(f, ())}
            if f in self.address_taken:
                sites |= {pc + 4 for pc in self.indirect_calls}
            work += self.jumps_in.get(f, ())  # a tail call returns to its caller's caller
        return sites

    def walk(self, reg, start, active):
        """Follow every path from start until it writes reg. Returns whether no
        path reads reg first (or leaves the known control flow), and the
        functions from which a path returns with reg not written."""
        returns, seen, work = set(), set(), [start]
        while work:
            pc = work.pop()
            if pc in seen:
                continue
            seen.add(pc)
            i = self.code.get(pc)
            if i is None or reg in (i.rs1, i.rs2):
                return False, returns
            if i.rd == reg:
                continue
            if pc in self.calls:
                target = self.calls[pc]
                for t in [target] if target is not None else sorted(self.address_taken):
                    if (reg, t) in active:
                        # recursion: the outer walk covers the callee's reads, and
                        # its return is taken to leave reg unwritten
                        work.append(pc + 4)
                        continue
                    ok, back = self.walk(reg, t, active | {(reg, t)})
                    if not ok:
                        return False, returns
                    if back:
                        work.append(pc + 4)
                continue
            targets = self.flow(pc)
            if targets is None:
                return False, returns
            if targets == ():
                returns.add(self.owner(pc))
            work += targets
        return True, returns

    @cache
    def dead_after(self, reg, pc):
        """Whether reg is written before it is read on every path from pc."""
        seen, work = set(), [pc]
        while work:
            start = work.pop()
            if start in seen:
                continue
            seen.add(start)
            ok, returns = self.walk(reg, start, frozenset())
            if not ok:
                return False
            for function in returns:
                work += self.return_sites(function)
        return True


def trip_count(name, induction_first, first, step, bound):
    """How often the branch executes when its induction register is `first` the
    first time and grows by `step` (mod 2^32); None when it never ends."""

    def taken(value):
        a, b = (value, bound) if induction_first else (bound, value)
        if name in ("blt", "bge"):
            a, b = sext(a, 32), sext(b, 32)
        return {
            "beq": a == b, "bne": a != b, "blt": a < b,
            "bge": a >= b, "bltu": a < b, "bgeu": a >= b,
        }[name]  # fmt: skip

    if name == "bne":
        # first + k * step = bound (mod 2^32)
        distance, low = bound - first & MASK, step & -step
        if distance % low:
            return None
        modulus = 2**32 // low
        return distance // low * pow(step // low, -1, modulus) % modulus + 1
    if name == "beq":
        return 1 if not taken(first) else 2
    # An order comparison changes only where the value passes the bound or
    # wraps, so go from one such point to the next. |step| wraps reach every
    # value that the sequence can take.
    signed = name in ("blt", "bge")
    bias = 2**31 if signed else 0
    value, limit, count = first + bias & MASK, bound + bias & MASK, 0
    for _ in range(2 * abs(step) + 4):
        if not taken(value - bias & MASK):
            return count + 1
        if step > 0:
            edges = [e for e in (limit, limit + 1, 2**32) if e > value]
            hops = -((value - min(edges)) // step)
        else:
            edges = [e for e in (limit, limit - 1, -1) if e < value]
            hops = -((max(edges) - value) // -step)
        hops = max(hops, 1)
        count += hops
        value = value + hops * step & MASK
    return None


class Loop:
    """A static backward branch, and the part of the rules that needs no log."""

    def __init__(self, program, branch):
        self.branch, self.start = branch, branch + program.code[branch].imm
        self.pcs = range(self.start, branch + 4, 4)
        self.inst = program.code[branch]
        self.function = program.symbols.get(program.owner(branch), "?")
        self.induction = self.addi = self.bound = None
        self.observed = []  # (first value, bound, arrival pc, iterations) of each entry
        body = [(pc, program.code[pc]) for pc in self.pcs]
        for reg, bound in ((self.inst.rs1, self.inst.rs2), (self.inst.rs2, self.inst.rs1)):
            writes = [(pc, i) for pc, i in body if i.rd == reg]
            if (
                reg != 0
                and len(writes) == 1
                and writes[0][1].name == "addi"
                and writes[0][1].rs1 == reg
                and writes[0][1].imm != 0
                and (bound == 0 or all(i.rd != bound for _, i in body))
            ):
                self.induction, self.bound = reg, bound
                self.addi, self.step = writes[0][0], writes[0][1].imm
        self.reads_induction = self.induction is not None and any(
            self.induction in (i.rs1, i.rs2) for pc, i in body if pc not in (self.addi, branch)
        )


def read_region(path, number, program, candidates):
    """The counts of a region: per pc, per edge, and per candidate's entry."""
    inside = {}
    for loop in candidates:
        for pc in loop.pcs:
            inside.setdefault(pc, []).append(loop)
    regs, idle, region, counting = [0] * 32, 0, 0, False
    executed, cycles, edges = Counter(), Counter(), Counter()
    previous, open_entries, ended = 0, {}, False
    with open(path) as log:
        for line in log:
            if line[0] == "i":
                idle += int(line[5:])
                continue
            if line[0] != "p":
                ended = ended or line.startswith("end ")
                continue
            f = line.split()
            pc, following = int(f[0][3:], 16), int(f[2][5:], 16)
            if counting:
                if f[7] != "trap=-":
                    fail(f"region {number} takes a trap at pc {pc:08x}, which the profile does not model")
                executed[pc] += 1
                cycles[pc] += idle + 1
                edges[previous, pc] += 1
                if program.words.get(pc) != int(f[1][5:], 16):
                    fail(f"the log's instruction at pc {pc:08x} is not the ELF's")
                for loop in inside.get(pc, ()):
                    if not loop.start <= previous <= loop.branch:
                        open_entries[loop] = [regs[loop.induction], regs[loop.bound], pc, 0]
                    if pc == loop.branch:
                        open_entries[loop][3] += 1
                        if following != loop.start:
                            loop.observed.append(tuple(open_entries.pop(loop)))
            idle, previous = 0, pc
            rd = int(f[3][3:])
            if rd:
                regs[rd] = int(f[4][4:], 16)
            if f[6].startswith("csr=" + MCOUNTINHIBIT):
                enables = int(f[6][8:], 16) == 0
                if counting and not enables:
                    # keep reading only as far as the region goes
                    return executed, cycles, edges
                if enables:
                    region += 1
                    counting = region == number
    if counting:
        fail(f"region {number} of {path} does not end")
    fail(f"{path} has {region} regions, not {number}" + ("" if ended else " (the log is cut off)"))


def classify(program, loops, edges):
    """Applies the rules of the module's docstring, inner loops first."""
    for loop in sorted(loops, key=lambda x: (len(x.pcs), x.branch)):
        loop.eligible, loop.level, loop.removable = False, 0, set()
        loop.reason = reason_of(program, loop, loops, edges)
        loop.eligible = not loop.reason


def reason_of(program, loop, loops, edges):
    nested = [
        x for x in loops
        if x is not loop and loop.start <= x.start and x.branch < loop.branch and x.eligible
    ]  # fmt: skip
    allowed = {x.branch for x in nested} | {loop.branch}
    body = [(pc, program.code[pc]) for pc in loop.pcs]
    if any(i.kind in ("branch", "jal", "jalr", "trap", "illegal") and pc not in allowed for pc, i in body):
        return "control transfer in body"
    if any(i.kind in ("system", "mret") for _, i in body):
        return "system instruction in body"
    if loop.induction is None or any(loop.addi in x.pcs for x in nested):
        return "not a counted loop"
    if not loop.observed:
        return "trip count not proven"
    for value, bound, arrival, iterations in loop.observed:
        first = value + loop.step & MASK if arrival <= loop.addi else value
        count = trip_count(loop.inst.name, loop.induction == loop.inst.rs1, first, loop.step, bound)
        if count is None:
            return "trip count not proven"
        if count != iterations:
            fail(f"the loop at {loop.branch:08x} ran {iterations} times, not the computed {count}")
    loop.removable = {loop.branch} | (set() if loop.reads_induction else {loop.addi})
    removed = loop.removable.union(*(x.removable for x in nested))
    if len(loop.pcs) - len(removed) < MIN_BODY:
        return "body too short"
    if any(b in loop.pcs and a not in loop.pcs and b != loop.start for a, b in edges):
        return "entry not at start"
    loop.level = 1 + max((x.level for x in nested), default=0)
    if loop.level > 2:
        return "third level"
    if not loop.reads_induction and not program.dead_after(loop.induction, loop.branch + 4):
        return "liveness not proven"
    return ""


def check_baseline(path, variant, workload, measured):
    with open(path, newline="") as f:
        rows = [
            r for r in csv.DictReader(f)
            if (r["variant"], r["arch"], r["benchmark"]) == (variant, "rv32im_zicsr", workload)
        ]  # fmt: skip
    if len(rows) != 1:
        fail(f"{path} has {len(rows)} rows for {variant} {workload}, not 1")
    wrong = [f"{k} is {v}, not {rows[0][k]}" for k, v in measured.items() if int(rows[0][k]) != v]
    if wrong:
        fail(f"{variant} {workload}: " + "; ".join(wrong))


def main():
    parser = argparse.ArgumentParser(description="Profile the loops of a region of a T4 retire log.")
    parser.add_argument("log")
    parser.add_argument("elf")
    parser.add_argument("region", type=int)
    parser.add_argument("--out", help="write the CSV here instead of to stdout")
    parser.add_argument("--baseline", help="check the region against a row of this t4.csv")
    parser.add_argument("--variant")
    parser.add_argument("--workload")
    parser.add_argument("--share", action="store_true", help="print <cycles>,<eligible cycles>,<share> to stdout")
    args = parser.parse_args()
    if args.baseline and not (args.variant and args.workload):
        parser.error("--baseline needs --variant and --workload")

    program = Program(args.elf)
    loops = [Loop(program, pc) for pc, i in program.code.items() if i.kind == "branch" and i.imm <= 0]
    executed, cycles, edges = read_region(
        args.log, args.region, program, [x for x in loops if x.induction is not None]
    )

    transfers = Counter()
    for (a, b), n in edges.items():
        if b != a + 4 and executed[a]:
            transfers[program.code[a].kind] += n
    # the edge into the region's first record belongs to the instruction before it
    outside = [e for e in edges if e[0] not in executed]
    if len(outside) != 1 or set(transfers) - {"branch", "jal", "jalr"}:
        fail(f"unexpected control transfers: {dict(transfers)}, {len(outside)} edges into the region")
    total = sum(cycles.values())
    print(
        f"region {args.region}: records={sum(executed.values())} cycles={total} "
        f"taken={sum(transfers.values())} (branch={transfers['branch']} jal={transfers['jal']} "
        f"jalr={transfers['jalr']})",
        file=sys.stderr,
    )
    if args.baseline:
        check_baseline(
            args.baseline, args.variant, args.workload,
            {"hpm_instret": sum(executed.values()), "hpm_cycles": total, "hpm2": sum(transfers.values())},
        )  # fmt: skip

    classify(program, loops, edges)
    out = open(args.out, "w", newline="") if args.out else sys.stdout
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    for x in sorted(loops, key=lambda x: x.branch):
        if not executed[x.branch]:
            continue
        entries = sum(n for (a, b), n in edges.items() if b in x.pcs and a not in x.pcs)
        writer.writerow(
            [f"{x.start:08x}", f"{x.branch:08x}", x.function, len(x.pcs), entries]
            + [executed[x.start], executed[x.branch], edges[x.branch, x.start]]
            + [sum(cycles[pc] for pc in x.pcs), "yes" if x.eligible else "no", x.reason]
            + [len(x.removable) if x.eligible else ""]
        )
    if args.out:
        out.close()
    union = {pc for x in loops if x.eligible for pc in x.pcs}
    share = sum(cycles[pc] for pc in union)
    if args.share:
        print(f"{total},{share},{share / total:.4f}")


if __name__ == "__main__":
    main()
