#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Check that the forms of the kernel suite differ in loop control alone.

    same-bodies.py <hwlp-kern-plain.elf> <hwlp-kern.elf> [<hwlp-kern-unroll4.elf>]

Each kernel is read from the linked files as a tree: instructions, and loops
with a count and a body, found by the labels body_<kernel>_<n> and
end_<kernel>_<n>. Only the instructions listed here may control a loop, and
only in these places. Everything else, in every body and around the loops, must
be the same words in the same order, and the counts must be equal.

  in every form   loop 0 counts with t6, loop 1 with t5, a software loop with t4
    li    counter, count        before the body
    addi  counter, counter, -1  behind the body
    bnez  counter, body         behind the addi
  hwlp-kern       in place of the addi and the bnez, for loop 0 and loop 1
    cv.setup  L, counter, end   between the li and the body
  hwlp-kern-unroll4, for loop 0: the body of the loop is 4 copies
    li    t6, count / 4         before the body
    li    t3, count % 4         behind that li
    addi, bnez with t6          behind the copies
    beqz  t3, past the remainder loop
    one more copy               body_<kernel>_r to end_<kernel>_r
    addi, bnez with t3          behind it

No other instruction may use t3 to t6. Exits 1 and names each difference.
"""

import re
import sys
from collections import namedtuple
from pathlib import Path

from profile import Program

T3, T4, T5, T6 = 28, 29, 30, 31
COPIES = 4
# number: 0 or 1, the loop that hwlp-kern gives to the hardware, or "software"
Loop = namedtuple("Loop", "number count body")


class Difference(Exception):
    pass


def words_of(items):
    """How many instructions of the body are not loop control, nested ones included."""
    return sum(words_of(i.body) if isinstance(i, Loop) else 1 for i in items)


class Form:
    """The kernels of one ELF. `form` is plain, hwlp or unroll4."""

    def __init__(self, path, form):
        self.form, self.name = form, Path(path).name
        program = Program(path)
        self.code, self.words, self.labels = program.code, program.words, program.labels
        self.used = {}  # text of a loop control instruction -> how often it occurs
        self.copies = {}  # kernel -> (pc of each copy of the innermost body)
        self.kernels = {
            name[5:]: range(address, address + size, 4)
            for name, (address, size) in self.labels.items()
            if name.startswith("kern_") and size
        }

    def label(self, name):
        if name not in self.labels:
            raise Difference(f"no label {name}")
        return self.labels[name][0]

    def expect(self, pc, ok, what):
        if not ok:
            raise Difference(f"{pc:#x} is {self.words.get(pc, 0):08x}, not `{what}`")
        self.used[what] = self.used.get(what, 0) + 1

    def li(self, pc, reg, name):
        """The constant of `li reg, constant` at pc."""
        i = self.code[pc]
        self.expect(pc, i.name == "addi" and (i.rd, i.rs1) == (reg, 0) and i.imm >= 0, f"li {name}")
        return i.imm

    def count_down(self, pc, reg, register, body):
        """addi and bnez at pc; returns the address behind them."""
        i, j = self.code[pc], self.code[pc + 4]
        self.expect(pc, i.name == "addi" and (i.rd, i.rs1, i.imm) == (reg, reg, -1), f"addi {register}, {register}, -1")
        back = j.name == "bne" and {j.rs1, j.rs2} == {reg, 0} and pc + 4 + j.imm == body
        self.expect(pc + 4, back, f"bnez {register}, body")
        return pc + 8

    def tree(self, kernel):
        """The kernel as a list of words and loops."""
        loops = {}  # address of the first control instruction -> level
        for name, (address, _) in self.labels.items():
            if match := re.fullmatch(rf"body_{kernel}_(\d)", name):
                level = int(match[1])
                hardware = self.words.get(address - 4, 0) & 0x7F == 0x2B
                control = 8 if hardware or self.form == "unroll4" and level == 0 else 4
                loops[address - control] = level
        if 0 not in loops.values():
            raise Difference(f"no label body_{kernel}_0")
        pcs = self.kernels[kernel]
        found = []
        items = self.items(kernel, pcs.start, pcs.stop, loops, found)
        if sorted(found) != sorted(loops.values()):
            raise Difference(f"found the loops {sorted(found)}, but the labels name {sorted(loops.values())}")
        return items

    def items(self, kernel, pc, end, loops, found):
        items = []
        while pc < end:
            if pc in loops:
                found.append(loops[pc])
                loop, pc = self.loop(kernel, loops[pc], pc, loops, found)
                items.append(loop)
                continue
            i = self.code[pc]
            if used := {T3, T4, T5, T6} & {i.rd, i.rs1, i.rs2}:
                raise Difference(f"{pc:#x} uses the loop counter x{min(used)}, but is not loop control")
            items.append(self.words[pc])
            pc += 4
        if pc != end:
            raise Difference(f"a loop runs past {end:#x}")
        return items

    def loop(self, kernel, level, pc, loops, found):
        """The loop whose control starts at pc, and the address behind it."""
        body, end = self.label(f"body_{kernel}_{level}"), self.label(f"end_{kernel}_{level}")
        word = self.words[body - 4]
        if self.form == "hwlp" and word & 0x7F == 0x2B:
            reg, register = {0: (T6, "t6"), 1: (T5, "t5")}[level]
            count = self.li(pc, reg, f"{register}, count")
            # end - (body - 4), the register, funct3, funct4, the loop and the opcode
            setup = (end - body + 4) // 4 << 20 | reg << 15 | 4 << 12 | 7 << 8 | level << 7 | 0x2B
            self.expect(body - 4, word == setup, f"cv.setup {level}, {register}, end")
            return Loop(level, count, self.items(kernel, body, end, loops, found)), end
        if self.form == "unroll4" and level == 0:
            return self.unrolled(kernel, pc, body, end)
        reg = self.code[pc].rd
        names = {T6: (0, "t6"), T5: (1, "t5"), T4: ("software", "t4")}
        number, register = names.get(reg, (None, "counter"))
        count = self.li(pc, reg if number is not None else None, f"{register}, count")
        if number not in (level, "software") or (self.form == "hwlp" and number != "software"):
            raise Difference(f"{pc:#x} counts loop {level} with {register}")
        items = self.items(kernel, body, end, loops, found)
        return Loop(number, count, items), self.count_down(end, reg, register, body)

    def unrolled(self, kernel, pc, body, end):
        passes, rest = self.li(pc, T6, "t6, count / 4"), self.li(pc + 4, T3, "t3, count % 4")
        size = (end - body) // COPIES
        if (end - body) % (4 * COPIES):
            raise Difference(f"the unrolled body has {(end - body) // 4} instructions, not {COPIES} copies")
        copies = [self.items(kernel, start, start + size, {}, []) for start in range(body, end, size)]
        self.copies[kernel] = list(range(body, end, size))
        pc = self.count_down(end, T6, "t6", body)
        body, end = self.label(f"body_{kernel}_r"), self.label(f"end_{kernel}_r")
        skip = self.code[pc]
        ok = skip.name == "beq" and {skip.rs1, skip.rs2} == {T3, 0} and pc + skip.imm == end + 8 and body == pc + 4
        self.expect(pc, ok, "beqz t3, past the remainder loop")
        copies.append(self.items(kernel, body, end, {}, []))
        self.copies[kernel].append(body)
        for n, copy in enumerate(copies):
            if copy != copies[0]:
                raise Difference(f"copy {n + 1} of the innermost body differs from copy 1")
        if not rest < COPIES:
            raise Difference(f"a remainder of {rest}")
        return Loop(0, COPIES * passes + rest, copies[0]), self.count_down(end, T3, "t3", body)


def compare(want, got, where):
    """Raise the first difference between two trees."""
    for n, (a, b) in enumerate(zip(want, got)):
        here = f"{where}, item {n + 1}"
        if isinstance(a, Loop) != isinstance(b, Loop):
            raise Difference(f"{here}: a loop in only one of the two")
        if not isinstance(a, Loop):
            if a != b:
                raise Difference(f"{here}: {b:08x} instead of {a:08x}")
            continue
        if (a.number, a.count) != (b.number, b.count):
            raise Difference(f"{here}: loop {b.number} of {b.count} instead of loop {a.number} of {a.count}")
        compare(a.body, b.body, f"{where}, loop {a.number}")
    if len(want) != len(got):
        raise Difference(f"{where}: {len(got)} items instead of {len(want)}")


def innermost(items):
    for i in items:
        if isinstance(i, Loop):
            return i.body if i.number == 0 else innermost(i.body)


def main():
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    forms = [Form(path, form) for path, form in zip(sys.argv[1:], ("plain", "hwlp", "unroll4"))]
    plain = forms[0]
    failed = not plain.kernels
    trees = {}
    for form in forms:
        if form.kernels.keys() != plain.kernels.keys():
            print(f"FAIL {form.name}: kernels {sorted(form.kernels)}, not {sorted(plain.kernels)}")
            failed = True
            continue
        for kernel in form.kernels:
            try:
                tree = form.tree(kernel)
                trees.setdefault(kernel, tree)
                compare(trees[kernel], tree, f"kern_{kernel}")
            except Difference as e:
                print(f"FAIL {form.name}: {kernel}: {e}")
                failed = True
    if failed:
        sys.exit(1)

    for kernel, tree in trees.items():
        print(f"{kernel}: {len(innermost(tree))} instructions in the innermost body, {words_of(tree)} in the kernel")
    for form in forms:
        print(f"{form.name}: loop control")
        for what, times in form.used.items():
            print(f"  {times:3} {what}")
        for kernel, copies in form.copies.items():
            print(f"  copies of body_{kernel}_0: " + " ".join(f"{pc:#x}" for pc in copies))
    print(f"same-bodies: PASS ({len(trees)} kernels, {len(forms)} forms)")


if __name__ == "__main__":
    main()
