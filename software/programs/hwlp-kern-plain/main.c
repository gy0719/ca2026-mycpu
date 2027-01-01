// SPDX-License-Identifier: MIT
// Runs the kernels of kernels.S, each in a counted region of its own, and
// prints the CRC-32 of what each wrote. The three forms of the kernels
// (hwlp-kern-plain, hwlp-kern, hwlp-kern-unroll4) are built with this file.
//
// scripts/hwlp/kern_ref.py computes expected.txt, and expected-no-m.txt for a
// build without M, without this code.

#include <mmio.h>
#include <stdint.h>
#include <stdio.h>

#define WORDS 256
#define TAPS 16

typedef void kernel_fn(uint32_t *out, const uint32_t *a, const uint32_t *b);

kernel_fn kern_copy, kern_dot, kern_fir, kern_matmul, kern_crc, kern_short;

static uint32_t a[WORDS], b[WORDS], out[WORDS];
static uint32_t samples[TAPS - 1 + WORDS];  // a, behind 15 zeros

#ifdef __riscv_mul
#define NEEDS_M(f) f
#else
#define NEEDS_M(f) 0  // the kernel uses mul, and this build has none
#endif

// The addresses come from this table, not from instructions in the region: how
// many of those the linker leaves depends on the size of the program, which is
// not the same for the three forms.
static const struct kernel {
    const char *name;
    kernel_fn *run;
    const uint32_t *a, *b;
    uint32_t words;  // of output
} kernels[] = {
    {"copy", kern_copy, a, b, WORDS},
    {"dot", NEEDS_M(kern_dot), a, b, 1},
    {"fir", NEEDS_M(kern_fir), samples + TAPS - 1, b, WORDS},
    {"matmul", NEEDS_M(kern_matmul), a, b, WORDS},
    {"crc", kern_crc, a, b, 1},
    {"short", kern_short, a, b, 1},
};

static uint32_t next_random(void)
{
    static uint32_t s = 1;

    s = 1664525u * s + 1013904223u;
    return s;
}

static uint32_t crc32(const void *data, uint32_t bytes)
{
    const uint8_t *p = data;
    uint32_t crc = 0xffffffffu;

    while (bytes--) {
        crc ^= *p++;
        for (int bit = 0; bit < 8; bit++)
            crc = (crc >> 1) ^ (0xedb88320u & -(crc & 1));
    }
    return ~crc;
}

int main(void)
{
    for (int i = 0; i < WORDS; i++)
        samples[TAPS - 1 + i] = a[i] = next_random();
    for (int i = 0; i < WORDS; i++)
        b[i] = next_random();

    for (unsigned i = 0; i < sizeof kernels / sizeof kernels[0]; i++) {
        const struct kernel *k = &kernels[i];

        if (!k->run) {
            printf("check: %s skip\n", k->name);
            continue;
        }
        for (int w = 0; w < WORDS; w++)
            out[w] = 0;
        bench_mark_start();
        k->run(out, k->a, k->b);
        bench_mark_stop();
        printf("check: %s %08x\n", k->name,
               (unsigned) crc32(out, 4 * k->words));
    }
    return 0;
}
