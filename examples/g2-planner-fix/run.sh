#!/usr/bin/env bash
# Build g2core's planner from a live checkout (HEAD and HEAD + guard.patch) for one or both cores,
# count it under QEMU, and replay the trace for the flamegraph.
#   G2_ROOT=~/g2 ./examples/g2-planner-fix/run.sh [all|m3|m7] [OUTPUT_DIRECTORY]
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
ARCH=${1:-all}
case $ARCH in all|m3|m7) ;; *) echo "usage: $0 [all|m3|m7] [OUTPUT_DIRECTORY]" >&2; exit 2;; esac
BUILD=${2:-$ROOT/build/g2-planner-fix}
mkdir -p "$BUILD"
BUILD=$(cd "$BUILD" && pwd)
if [[ $ARCH == all ]]; then
    for arch in m3 m7; do "$HERE/run.sh" "$arch" "$BUILD/$arch"; done
    python3 "$HERE/compare.py" "$BUILD" | tee "$BUILD/compare.md"
    exit
fi
if [[ $# -lt 2 ]]; then BUILD="$BUILD/$ARCH"; mkdir -p "$BUILD"; fi
export QB_CPU=$ARCH
source "$ROOT/harness/env.sh"
export QB_WS=${QB_WS:-$([[ $ARCH == m3 ]] && echo 1 || echo 3)}
G2_ROOT=${G2_ROOT:-$HOME/g2}
CXX=${QB_CXX:-arm-none-eabi-g++}
# g2core/Makefile: -Os; Motate arch/arm.mk: C++17, no RTTI/exceptions, strict volatile bitfields; no LTO.
CXXFLAGS="$QB_CFLAGS -std=gnu++17 -fno-rtti -fno-exceptions -fstrict-volatile-bitfields -fdiagnostics-show-option"
"$QB_CC" $QB_CFLAGS -c "$QB/start.c" -o "$BUILD/start.o"
printf '%s\n' "$("$CXX" --version | head -1)" "$CXXFLAGS" > "$BUILD/compiler.txt"

for variant in guard; do
    V="$BUILD/$variant"
    mkdir -p "$V"
    python3 "$HERE/extract.py" "$G2_ROOT" "$V"
    guarded=0
    if [[ $variant == guard ]]; then guarded=1; fi   # the guard is already merged in these trees
    objs=()
    for f in planner plan_line plan_zoid plan_exec util; do
        # g2 sources are compiled as g2 compiles them: no -Werror on code we do not own.
        "$CXX" $CXXFLAGS -w -I"$HERE/include" -I"$V/g2core" -include "$HERE/include/hal.h" \
            -c "$V/g2core/$f.cpp" -o "$V/$f.o"
        objs+=("$V/$f.o")
    done
    "$CXX" $CXXFLAGS -Wall -Wno-unused-parameter -I"$HERE/include" -I"$V/g2core" -I"$V" -DGUARDED=$guarded \
        -c "$HERE/main.cpp" -o "$V/main.o"
    "$CXX" $CXXFLAGS -T "$HERE/link.ld" -nostartfiles --specs=nano.specs -Wl,--gc-sections \
        -Wl,-Map,"$V/benchmark.map" "$BUILD/start.o" "$V/main.o" "${objs[@]}" -o "$V/benchmark.elf" -lm
    arm-none-eabi-objdump -h -d -C "$V/benchmark.elf" > "$V/disassembly.txt"
    arm-none-eabi-nm -n -C "$V/benchmark.elf" > "$V/symbols.txt"

    START_NS=$(date +%s%N)
    QB_PC_TRACE="$V/benchmark.pcs" "$QB/run_fast.sh" "$V/benchmark.elf" "$V/benchmark"
    REPLAY_NS=$(date +%s%N)
    python3 "$QB/count.py" "$V/benchmark.elf" - "$V/benchmark.out" \
        --cpu "$ARCH" --ws "$QB_WS" --pc-trace "$V/benchmark.pcs" \
        --flamegraph "$V/flamegraph.html" > "$V/replayed.json"
    END_NS=$(date +%s%N)
    cmp "$V/benchmark.json" "$V/replayed.json"
    grep -q '^# g2-planner audits passed' "$V/benchmark.out" || { grep '^#' "$V/benchmark.out" >&2; exit 1; }
    python3 "$QB/report.py" "$V/benchmark.json" --mhz $([[ $ARCH == m3 ]] && echo 84 || echo 300) \
        --title "g2 planner ($variant): $ARCH, square and serpentine, Othermill settings" \
        --elf "$V/benchmark.elf" --compiler "$("$CXX" --version | head -1) $CXXFLAGS" \
        --output "$V/report.md"
    printf '{"qemu_collection_seconds": %s, "replay_and_flamegraph_seconds": %s}\n' \
        "$(( (REPLAY_NS - START_NS) / 1000000 ))e-3" "$(( (END_NS - REPLAY_NS) / 1000000 ))e-3" > "$V/timings.json"
    rm -f "$V/benchmark.pcs"   # hundreds of MB; the flamegraph and JSON keep what it held
    printf 'Wrote %s/report.md and flamegraph.html\n' "$V"
done
