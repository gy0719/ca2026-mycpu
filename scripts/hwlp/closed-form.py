#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Check the kernels' rows of prediction.csv against the formula of the model.

    closed-form.py <prediction.csv> [--table]

For each loop that hwlp-kern has in hardware, docs/hwlp/model.md derives

    delta = R N + F T + S - U E - P U E

The terms below are derived by hand from kernels.inc and the hazard table of
4-pipeline/README.md. Nothing here runs or reads the re-timing of predict.py, so
the two agree only if both are right. Exits 1 if a kernel's delta differs.
--table also prints the terms of every loop, as in model.md.
"""

import csv
import sys

R, U = 2, 1  # addi and bnez per iteration, one setup instruction per entry
CORES = ("Stall", "Forward", "EarlyBranch", "CV32E40P")
F = dict(zip(CORES, (2, 2, 1, 2)))  # bubbles of a taken branch
P = dict(zip(CORES, (5, 5, 5, 0)))  # cycles of a setup instruction besides its own
BRANCH = dict(zip(CORES, (2, 0, 1, 0)))  # stall of the bnez behind its addi

# Every hazard below needs a distance of 1 or 2 and no forwarding, so only Stall
# has it: 2 cycles at distance 1, 1 at distance 2.
# kernel: (loop, N, T, E,
#          cycles that Stall loses to a hazard across the entry, which the
#          setup instruction hides, cycles that it loses to hazards that the
#          removed instructions hid)
LOOPS = {
    "copy": [(0, 256, 255, 1, 0, 0)],
    # exit: add t2 / sw t2
    "dot": [(0, 256, 255, 1, 0, 2)],
    "fir": [
        (0, 4096, 3840, 256, 0, 2 * 256),  # exit: add t2 / sw t2
        (1, 256, 255, 1, 0, 1 * 255),  # wrap: addi a1 / mv a3 / mv a4, a1
    ],
    "matmul": [
        (0, 4096, 3840, 256, 0, 2 * 256),  # exit: add t2 / sw t2
        (1, 256, 240, 16, 0, 1 * 240),  # wrap: addi a5 / mv a3 / mv a4, a5
    ],
    "crc": [
        # entry, plain: xor t2 / li t6 / andi t0, t2; wrap: xor t2 / andi t0, t2
        (0, 2048, 1792, 256, 1 * 256, 2 * 1792),
        # entry, plain: lbu t1 / li t5 / xor t2, t2, t1; wrap: lbu t1 / addi a1 / xor
        (1, 256, 255, 1, 1 * 1, 1 * 255),
    ],
    # wrap: addi t2 / addi t2
    "short": [(0, 256, 192, 64, 0, 2 * 192)],
}


def terms(core, loop):
    """S and delta."""
    _, n, t, e, hidden, exposed = loop
    s = BRANCH[core] * n + (hidden - exposed if core == "Stall" else 0)
    return s, R * n + F[core] * t + s - U * e - P[core] * U * e


def main():
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["--table"]):
        sys.exit(__doc__)
    with open(sys.argv[1], newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["form"] == "hwlp" and not r["loop"]]
    found = {(r["variant"] if r["core"] == "mycpu" else "CV32E40P", r["kernel"]): int(r["delta"]) for r in rows}
    if len(rows) != len(found) or found.keys() != {(c, k) for c in CORES for k in LOOPS}:
        sys.exit(f"closed-form: {sys.argv[1]} does not have one hwlp row per core and kernel")
    wrong = 0
    if "--table" in sys.argv:
        print("| Variant | Kernel | Loop | N | T | E | S | delta |\n|---|---|---|---|---|---|---|---|")
    for core in CORES:
        for kernel, loops in LOOPS.items():
            total = 0
            for loop in loops:
                s, delta = terms(core, loop)
                total += delta
                if "--table" in sys.argv:
                    print(f"| {core} | {kernel} | {' | '.join(map(str, loop[:4]))} | {s} | {delta} |")
            if total != found[core, kernel]:
                print(f"FAIL {core} {kernel}: the formula gives {total}, predict.py {found[core, kernel]}")
                wrong += 1
    if wrong:
        sys.exit(1)
    print(f"closed-form: PASS ({len(found)} kernels, the formula equals predict.py)")


if __name__ == "__main__":
    main()
