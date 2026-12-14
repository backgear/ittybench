#!/usr/bin/env bash
# MARLIN_ROOT=~/marlin ./examples/marlin/run.sh [all|m3|m7] [OUTPUT_DIRECTORY]
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
ARCH=${1:-all}
case "$ARCH" in all|m3|m7) ;; *) echo "usage: $0 [all|m3|m7] [OUTPUT_DIRECTORY]" >&2; exit 2;; esac
BUILD=${2:-$ROOT/build/marlin}
mkdir -p "$BUILD"
BUILD=$(cd "$BUILD" && pwd)
if [[ $ARCH == all ]]; then
    start=$(date +%s%N)
    for arch in m3 m7; do "$HERE/run.sh" "$arch" "$BUILD/$arch"; done
    python3 "$HERE/compare.py" "$BUILD" | tee "$BUILD/comparison.md"
    printf '{"wall_seconds": %.3f}\n' "$(python3 -c "print(($(date +%s%N)-$start)/1e9)")" > "$BUILD/timings-all.json"
    exit
fi
if [[ $# -lt 2 ]]; then BUILD="$BUILD/$ARCH"; mkdir -p "$BUILD"; fi
export QB_CPU=$ARCH
# Match common_stm32's GCC 12.3 package when it is available.
if [[ -z ${QB_TOOLCHAIN:-} && -x $HOME/.platformio/packages/toolchain-gccarmnoneeabi/bin/arm-none-eabi-g++ ]]; then
    export QB_TOOLCHAIN=$HOME/.platformio/packages/toolchain-gccarmnoneeabi/bin
fi
source "$ROOT/harness/env.sh"
export QB_WS=${QB_WS:-$([[ $ARCH == m3 ]] && echo 1 || echo 3)}
MARLIN_ROOT=${MARLIN_ROOT:-$HOME/marlin}
CXX=${QB_CXX:-arm-none-eabi-g++}
# Arduino_Core_STM32 2.6.0 selects fpv4-sp-d16 even for cortex-m7.
# Keep that native single-precision instruction subset, not harness/env.sh's fpv5-d16.
if [[ $ARCH == m7 ]]; then QB_ARCH_FLAGS='-mcpu=cortex-m7 -mfpu=fpv4-sp-d16 -mfloat-abi=hard'; fi
COMMON="$QB_ARCH_FLAGS -mthumb -Os -g3 -fno-lto -ffunction-sections -fdata-sections -fsingle-precision-constant -DNDEBUG -D__MARLIN_FIRMWARE__"
CXXFLAGS="$COMMON -std=gnu++17 -fno-threadsafe-statics -fno-rtti -fno-exceptions -fno-use-cxa-atexit -fno-sized-deallocation --param max-inline-insns-single=500 -Wno-register"
"$QB_CC" $COMMON -c "$QB/start.c" -o "$BUILD/start.o"
for mode in trapezoid s-curve; do
    start=$(date +%s%N)
    V="$BUILD/$mode"; mkdir -p "$V"
    python3 "$HERE/extract.py" "$MARLIN_ROOT" "$V"
    sc=0; [[ $mode != s-curve ]] || sc=1
    flags="$CXXFLAGS -DS_CURVE_ACCELERATION=$sc -I$HERE -I$V -I$ROOT"
    printf '%s\n' "$("$CXX" --version | head -1)" "$flags" > "$V/compiler.txt"
    for name in kernel main inputs; do
        source="$HERE/$name.cpp"; [[ $name != kernel ]] || source="$V/kernel.cpp"
        "$CXX" $flags -Wall -Wextra -Wno-unused-function -c "$source" -o "$V/$name.o"
    done
    "$CXX" $flags -E "$V/kernel.cpp" -o "$V/kernel-preprocessed.cpp"
    "$CXX" $flags -T "$HERE/link.ld" -nostartfiles --specs=nano.specs \
        -Wl,--gc-sections -Wl,-Map,"$V/benchmark.map" "$BUILD/start.o" "$V/main.o" "$V/inputs.o" "$V/kernel.o" -o "$V/benchmark.elf" -lm
    arm-none-eabi-objdump -drC "$V/kernel.o" > "$V/kernel-disassembly.txt"
    arm-none-eabi-objdump -hdC "$V/benchmark.elf" > "$V/disassembly.txt"
    arm-none-eabi-nm -nC "$V/benchmark.elf" > "$V/symbols.txt"
    python3 "$HERE/check_disassembly.py" "$V" "$ARCH" > "$V/disassembly-check.txt"
    compiled=$(date +%s%N)
    QB_PC_TRACE="$V/benchmark.pcs" "$QB/run_fast.sh" "$V/benchmark.elf" "$V/benchmark"
    collected=$(date +%s%N)
    grep -q '^# Marlin audits passed' "$V/benchmark.out"
    python3 "$QB/count.py" "$V/benchmark.elf" - "$V/benchmark.out" --cpu "$ARCH" --ws "$QB_WS" \
        --pc-trace "$V/benchmark.pcs" --flamegraph "$V/flamegraph.html" > "$V/replayed.json"
    cmp "$V/benchmark.json" "$V/replayed.json"
    python3 "$QB/report.py" "$V/benchmark.json" --mhz $([[ $ARCH == m3 ]] && echo 72 || echo 480) \
        --title "Marlin STM32 arithmetic: $ARCH, $mode" --elf "$V/benchmark.elf" \
        --compiler "$(head -1 "$V/compiler.txt") $flags" --output "$V/report.md"
    ended=$(date +%s%N)
    python3 - "$start" "$compiled" "$collected" "$ended" > "$V/timings.json" <<'PY'
import json, sys
s,b,c,e=map(int,sys.argv[1:])
print(json.dumps(dict(build_seconds=(b-s)/1e9,qemu_collection_seconds=(c-b)/1e9,replay_report_seconds=(e-c)/1e9,wall_seconds=(e-s)/1e9),indent=2))
PY
    rm "$V/benchmark.pcs"
    printf 'Wrote %s/report.md and flamegraph.html\n' "$V"
done
