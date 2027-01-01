#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Check the hardware loops (Xcvhwlp) of a linked program.

    check-elf.py <elf>          exits 1 and names each violation

The assembler knows neither the instructions, which hwlp.h emits as words, nor
the rules of a hardware loop, and the core does not report a violation: its
behavior is then undefined. This script checks, in the linked file:

  encoding    every word of opcode 0101011 is one of the eight instructions,
              with 0 in the fields it does not use
  distance    the encoded distance reaches the label that the source names
              (section .hwlp.labels): one that does not fit in its field, such
              as the end of a cv.setupi body of more than 30 instructions, was
              cut off without a message
  constraint  the rules of CV32E40P v1.8.3, corev_hw_loop.rst lines 54 to 83

A loop is an (L, start, end) that is known when its count is written. The values
follow the control flow from each function's entry; a call is taken to leave
them unchanged. A loop whose start or end comes from a register (cv.start,
cv.end) is not known here, and the last line of the output counts those: only
the golden model checks them, at run time.
"""

import struct
import sys
from pathlib import Path

from profile import Program

NAMES = "starti start endi end counti count setupi setup".split()
WITH_LABEL = ("starti", "endi", "setupi", "setup")
DRET = 0x7B200073


class HwLoop:
    """One Xcvhwlp instruction: name, loop, source register, target address and count."""

    def __init__(self, pc, word):
        self.error = None
        funct3, funct4 = word >> 12 & 7, word >> 8 & 15
        uimm, rs1 = word >> 20, word >> 15 & 31
        self.name, self.loop = "?", word >> 7 & 1
        self.target = self.count = None
        if funct3 != 4 or funct4 > 7:
            self.error = f"{word:#010x} is a reserved encoding of opcode 0101011"
            return
        self.name = NAMES[funct4]
        if self.name in ("starti", "endi", "counti") and rs1 != 0:
            self.error = f"cv.{self.name} with a nonzero rs1 field"
        if self.name in ("start", "end", "count") and uimm != 0:
            self.error = f"cv.{self.name} with a nonzero immediate field"
        if self.name in WITH_LABEL:
            self.target = pc + 4 * (rs1 if self.name == "setupi" else uimm)
        if self.name in ("counti", "setupi"):
            self.count = uimm


class Checker:
    def __init__(self, path):
        self.program = Program(path)
        self.errors = []
        self.insts = {
            pc: HwLoop(pc, word) for pc, word in sorted(self.program.words.items()) if word & 0x7F == 0x2B
        }
        self.loops = {}  # (L, start, end) -> the addresses that activate it
        self.unknown = set()  # the addresses that activate a loop not known here

    def error(self, pc, message):
        owner = self.program.owner(pc)
        place = f" <{self.program.symbols[owner]}+{pc - owner:#x}>" if owner is not None else ""
        self.errors.append(f"{pc:08x}{place}: {message}")

    def next_pcs(self, pc):
        """Where control goes from pc, a call being taken to return."""
        if pc in self.insts or pc in self.program.calls:
            return (pc + 4,)
        return [t for t in self.program.flow(pc) or () if t in self.program.code]

    def check_words(self):
        for pc, inst in self.insts.items():
            if inst.error:
                self.error(pc, inst.error)
            elif inst.target is not None and inst.target - 4 not in self.program.code:
                self.error(pc, f"cv.{inst.name} names {inst.target:#x}, which is not behind an instruction")

    def check_labels(self):
        """Returns how many distances were compared with their labels."""
        table = self.program.unloaded.get(".hwlp.labels", b"")
        listed = set()
        for pc, label in struct.iter_unpack("<II", table):
            inst = self.insts.get(pc)
            listed.add(pc)
            if inst is None or inst.target is None:
                self.error(pc, "listed in .hwlp.labels, but not an instruction with a label")
            elif inst.target != label:
                limit = 31 if inst.name == "setupi" else 4095
                self.error(
                    pc,
                    f"cv.{inst.name} encodes a distance of {(inst.target - pc) // 4} instructions, "
                    f"but its label is at {(label - pc) / 4:g} (the field holds 0 to {limit})",
                )
        return len(listed)

    def find_loops(self):
        """Follow the start and end of both loops along the control flow."""
        nothing = (None, None)
        states = {}  # pc -> the (start, end) pairs that can arrive, per loop
        visited = set()
        roots = {address for address, size in self.program.labels.values() if size}
        roots |= {t for t in self.program.calls.values() if t is not None}
        unreached = iter(self.insts)
        work = [(pc, ({nothing}, {nothing})) for pc in sorted(roots)]
        while True:
            while work:
                pc, arriving = work.pop()
                if pc not in self.program.code:
                    continue
                state = states.setdefault(pc, (set(), set()))
                if pc in visited and all(a <= s for a, s in zip(arriving, state)):
                    continue
                visited.add(pc)
                for have, new in zip(state, arriving):
                    have |= new
                leaving = self.execute(pc, state)
                work += [(t, leaving) for t in self.next_pcs(pc)]
            # code that only an address reaches, such as a trap handler
            pc = next((pc for pc in unreached if pc not in visited), None)
            if pc is None:
                return
            work = [(pc, ({nothing}, {nothing}))]

    def execute(self, pc, state):
        pairs = [set(s) for s in state]
        inst = self.insts.get(pc)
        if inst is None or inst.error:
            return pairs
        mine = pairs[inst.loop]
        if inst.name in ("starti", "start"):
            mine = {(inst.target, end) for _, end in mine}
        elif inst.name in ("endi", "end"):
            mine = {(start, inst.target) for start, _ in mine}
        elif inst.name in ("setupi", "setup"):
            mine = {(pc + 4, inst.target)}
        pairs[inst.loop] = mine
        if inst.name in ("counti", "count", "setupi", "setup") and inst.count != 0:
            for start, end in mine:
                if start is None or end is None:
                    self.unknown.add(pc)
                else:
                    self.loops.setdefault((inst.loop, start, end), set()).add(pc)
        return pairs

    def check_loop(self, loop, start, end):
        code, words = self.program.code, self.program.words
        where = f"hardware loop {loop} from {start:#x} to {end:#x}"
        if end <= start:
            self.error(start, f"{where}: the end is not behind the start")
            return
        if end - start < 12:
            self.error(start, f"{where}: {(end - start) // 4} instructions, at least 3 are needed")
        for pc in range(start, end, 4):
            if pc not in code:
                self.error(start, f"{where}: {pc:#x} is not code")
                return
            i, other = code[pc], self.insts.get(pc)
            if words[pc] & 3 != 3:
                self.error(pc, f"{where}: compressed instruction in the body")
            if i.kind in ("branch", "jal", "jalr"):
                self.error(pc, f"{where}: {i.name} in the body")
            if i.kind == "mret" or i.name in ("fence", "wfi") or words[pc] == DRET:
                self.error(pc, f"{where}: {'dret' if words[pc] == DRET else i.name} in the body")
            if other and other.loop == loop:
                self.error(pc, f"{where}: cv.{other.name} changes the loop in its own body")
        for target, sources in self.entries.items():
            if start < target < end:
                for pc in sources:
                    if not start <= pc < end:
                        self.error(pc, f"{where}: entered at {target:#x}, not at its start")

    def check_nesting(self):
        for inner in (key for key in self.loops if key[0] == 0):
            for outer in (key for key in self.loops if key[0] == 1):
                (_, start0, end0), (_, start1, end1) = inner, outer
                if end0 <= start1 or end1 <= start0:
                    continue
                if not (start1 <= start0 and end1 >= end0 + 8):
                    self.error(
                        start0,
                        f"hardware loop 0 from {start0:#x} to {end0:#x} in loop 1 from {start1:#x} to "
                        f"{end1:#x}: loop 1 must start no later and end at least 8 bytes later",
                    )

    def run(self):
        self.check_words()
        compared = self.check_labels()
        self.find_loops()
        self.entries = {}  # target of a branch, jump or call -> where from
        for pc, i in self.program.code.items():
            targets = [self.program.calls.get(pc)] if pc in self.program.calls else self.program.flow(pc) or ()
            if i.kind in ("branch", "jal", "jalr"):
                for target in targets:
                    if target is not None and target != pc + 4:
                        self.entries.setdefault(target, []).append(pc)
        for key in sorted(self.loops):
            self.check_loop(*key)
        self.check_nesting()
        return compared


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    checker = Checker(sys.argv[1])
    compared = checker.run()
    name = Path(sys.argv[1]).name
    for message in dict.fromkeys(checker.errors):
        print(f"check-elf: {name}: {message}", file=sys.stderr)
    with_label = sum(i.target is not None for i in checker.insts.values())
    print(
        f"check-elf: {'FAIL' if checker.errors else 'PASS'} {name}: {len(checker.insts)} hardware loop "
        f"instructions, {compared} of {with_label} distances compared with their labels, "
        f"{len(checker.loops)} loops checked, {len(checker.unknown)} not known here"
    )
    sys.exit(1 if checker.errors else 0)


if __name__ == "__main__":
    main()
