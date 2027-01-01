#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Compute what the hwlp-kern programs print, from the definition of each kernel.

    kern_ref.py [--no-m]        writes the expected output to stdout

With --no-m, the output of a build without the M extension, which skips the
kernels that use mul. The inputs are 512 words of s = 1664525 * s + 1013904223
(mod 2^32) from s = 1, the first being the one after the seed: a[0..255] and
then b[0..255].
"""

import struct
import sys
import zlib

MASK = 0xFFFFFFFF
WORDS, TAPS, SIDE = 256, 16, 16


def inputs():
    s, words = 1, []
    for _ in range(2 * WORDS):
        s = (1664525 * s + 1013904223) & MASK
        words.append(s)
    return words[:WORDS], words[WORDS:]


def words_to_bytes(words):
    return struct.pack(f"<{len(words)}I", *(w & MASK for w in words))


def kernels(a, b):
    """The output buffer of each kernel."""
    n = range(SIDE)
    return {
        "copy": a,
        "dot": [sum(x * y for x, y in zip(a, b))],
        "fir": [sum(b[k] * a[i - k] for k in range(TAPS) if i >= k) for i in range(WORDS)],
        "matmul": [sum(a[SIDE * i + k] * b[SIDE * k + j] for k in n) for i in n for j in n],
        "crc": [zlib.crc32(words_to_bytes(a)[:256])],
        "short": [64 * 4 * (1 + 2 + 3)],
    }


def main():
    if sys.argv[1:] not in ([], ["--no-m"]):
        sys.exit(__doc__)
    for name, out in kernels(*inputs()).items():
        skip = "--no-m" in sys.argv and name in ("dot", "fir", "matmul")
        print(f"check: {name} " + ("skip" if skip else f"{zlib.crc32(words_to_bytes(out)):08x}"))


if __name__ == "__main__":
    main()
