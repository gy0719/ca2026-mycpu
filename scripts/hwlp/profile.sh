#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Profile the benchmarks on the three variants of T4 (without hardware loops).
#
# Usage: profile.sh        (from any directory; run `make -C 4-pipeline bench`
#                           and copy its CSV to results/hwlp/baseline/ first)
#
# Writes the retire logs to build/hwlp/ and, in results/hwlp/:
#   loops-<variant>-<workload>.csv   every loop of the region (profile.py)
#   eligible.csv                     the eligible ones, with variant and workload
#   eligible-share.csv               the cycles of the union of eligible bodies
# profile.py checks every region against the baseline and fails on a difference.
#
# The models are built one after another, since they share sbt's build; the
# simulations and then the analyses run at the same time.

set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
elfs=$root/build/sw/mycpu/rv32im_zicsr
logs=$root/build/hwlp
results=$root/results/hwlp
timing=(I_WAIT=0 D_WAIT=0 DIV_LATENCY=34 TICK_DIVISOR=1)
variants=(Stall Forward EarlyBranch)
programs=(dhrystone duremark qrcode)
workloads=(dhrystone:1:dhrystone duremark:1:duremark qrcode:1:qrcode-table-L qrcode:4:qrcode-table-H)
mkdir -p "$logs"

pids=()
# wait_all: every job of `pids`; fails if one of them failed
wait_all() {
    local pid failed=0
    for pid in "${pids[@]}"; do
        wait "$pid" || failed=1
    done
    pids=()
    [ $failed = 0 ] || { echo "profile.sh: a job failed, see $logs/*.out" >&2; exit 1; }
}

for variant in "${variants[@]}"; do
    make -s -C "$root/4-pipeline" verilator software VARIANT="$variant" "${timing[@]}" > "$logs/build-$variant.out" 2>&1 || {
        tail -n 20 "$logs/build-$variant.out" >&2
        exit 1
    }
    vsim=$(make -s -C "$root/4-pipeline" vsim-path VARIANT="$variant" "${timing[@]}")
    for program in "${programs[@]}"; do
        "$vsim" +elf="$elfs/$program.elf" +max-cycles=2000000000 \
            +retire-log="$logs/$variant-$program.log" > "$logs/$variant-$program.out" 2>&1 &
        pids+=($!)
    done
done
wait_all

for variant in "${variants[@]}"; do
    for run in "${workloads[@]}"; do
        IFS=: read -r program region workload <<< "$run"
        python3 "$root/scripts/hwlp/profile.py" "$logs/$variant-$program.log" "$elfs/$program.elf" "$region" \
            --baseline "$results/baseline/t4.csv" --variant "$variant" --workload "$workload" \
            --out "$results/loops-$variant-$workload.csv" --share \
            > "$logs/share-$variant-$workload" 2> "$logs/profile-$variant-$workload.out" &
        pids+=($!)
    done
done
wait_all

{
    echo "variant,workload,$(head -n 1 "$results/loops-Forward-dhrystone.csv")"
    for variant in "${variants[@]}"; do
        for run in "${workloads[@]}"; do
            awk -F, -v key="$variant,${run##*:}" '$10 == "yes" { print key "," $0 }' \
                "$results/loops-$variant-${run##*:}.csv"
        done
    done
} > "$results/eligible.csv"
{
    echo "variant,workload,cycles,eligible_cycles,share"
    for variant in "${variants[@]}"; do
        for run in "${workloads[@]}"; do
            echo "$variant,${run##*:},$(cat "$logs/share-$variant-${run##*:}")"
        done
    done
} > "$results/eligible-share.csv"
cat "$results/eligible-share.csv"
