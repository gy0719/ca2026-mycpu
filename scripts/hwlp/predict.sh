#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Predict the hardware loops' cycles from runs of T4 without them.
#
# Usage: predict.sh        (from any directory)
#
# Runs hwlp-kern-plain and the benchmarks on the three variants with a retire
# log, checks that predict.py re-times every region to exactly the counts of the
# core (transform identity), and writes results/hwlp/prediction.csv:
#   one row per core, variant, kernel and form, with the predicted counts;
#     delta is what the hardware loops save
#   one row per eligible loop of the benchmarks: delta is what its conversion
#     saves after those of the rows above it, and nop_cost what the nops cost that
#     CV32E40P's constraint on nested loops needs
# closed-form.py then checks the kernels' rows against the formula of
# docs/hwlp/model.md.
#
# The prediction is fixed once it is tagged hwlp-prediction. From then on the
# script leaves the file alone and fails if it would differ.

set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
elfs=$root/build/sw/mycpu/rv32im_zicsr
logs=$root/build/hwlp
results=$root/results/hwlp
predict=$root/scripts/hwlp/predict.py
timing=(I_WAIT=0 D_WAIT=0 DIV_LATENCY=34 TICK_DIVISOR=1)
variants=(Stall Forward EarlyBranch)
programs=(hwlp-kern-plain dhrystone duremark qrcode)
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
    [ $failed = 0 ] || { echo "predict.sh: a job failed" >&2; exit 1; }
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

# benchmark <variant> <program> <region> <workload>
benchmark() {
    local log=$logs/$1-$2 loops=(--eligible "$results/eligible.csv" --workload "$4" --region "$3")
    python3 "$predict" "$log.log" "$1" identity --measured "$log.out" "${loops[@]}" > /dev/null
    python3 "$predict" "$log.log" "$1" hwlp "${loops[@]}" > "$logs/predict-$1-$4"
}

for variant in "${variants[@]}"; do
    log=$logs/$variant-hwlp-kern-plain
    python3 "$predict" "$log.log" "$variant" identity --measured "$log.out" > "$logs/predict-$variant-identity" &
    pids+=($!)
    python3 "$predict" "$log.log" "$variant" hwlp > "$logs/predict-$variant-hwlp" &
    pids+=($!)
    for run in "${workloads[@]}"; do
        IFS=: read -r program region workload <<< "$run"
        benchmark "$variant" "$program" "$region" "$workload" &
        pids+=($!)
    done
done
# the records are the same on every variant
for transform in identity hwlp; do
    python3 "$predict" "$logs/Forward-hwlp-kern-plain.log" CV32E40P "$transform" > "$logs/predict-CV32E40P-$transform" &
    pids+=($!)
done
wait_all

# kernels <core> <variant> <basis> <file prefix>: the rows of both forms
kernels() {
    paste -d, "$4-identity" "$4-hwlp" | awk -F, -v OFS=, -v key="$1,$2" -v basis="$3" '{
        print key, $1, "plain", "", basis, $2, $3, $4, $5, $6, $7, $8, "", ""
        print key, $1, "hwlp", "", basis, $10, $11, $12, $13, $14, $15, $16, $8 - $16, ""
    }'
}
new=$logs/prediction.csv
{
    echo "core,variant,kernel,form,loop,basis,instret,hpm1,hpm2,hpm4,hpm5,hpm8,cycles,delta,nop_cost"
    for variant in "${variants[@]}"; do
        kernels mycpu "$variant" retimed "$logs/predict-$variant"
    done
    kernels cv32e40p - analytic "$logs/predict-CV32E40P"
    for variant in "${variants[@]}"; do
        for run in "${workloads[@]}"; do
            awk -F, -v OFS=, -v key="mycpu,$variant,${run##*:},hwlp" \
                '{ print key, $1 "-" $2, "retimed", "", "", "", "", "", "", "", $3, $4 }' \
                "$logs/predict-$variant-${run##*:}"
        done
    done
} > "$new"
python3 "$root/scripts/hwlp/closed-form.py" "$new"

if git -C "$root" rev-parse -q --verify refs/tags/hwlp-prediction > /dev/null; then
    cmp "$new" "$results/prediction.csv" || { echo "predict.sh: the tagged prediction differs from $new" >&2; exit 1; }
    echo "predict.sh: PASS, results/hwlp/prediction.csv is reproduced"
else
    cp "$new" "$results/prediction.csv"
    echo "predict.sh: PASS, wrote results/hwlp/prediction.csv"
fi
