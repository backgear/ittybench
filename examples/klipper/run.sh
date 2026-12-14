#!/usr/bin/env bash
# KLIPPER_ROOT=~/klipper ./examples/klipper/run.sh [all|m3|m7] [OUTPUT_DIRECTORY]
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
ARCH=${1:-all}
case $ARCH in all|m3|m7) ;; *) echo "usage: $0 [all|m3|m7] [OUTPUT_DIRECTORY]" >&2; exit 2;; esac
BUILD=${2:-$ROOT/build/klipper}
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
# Klipper's STM32 Makefile does not enable hardware floating point, even on M7.
QB_ARCH_FLAGS="-mcpu=cortex-$ARCH -mfloat-abi=soft"
export QB_WS=${QB_WS:-$([[ $ARCH == m3 ]] && echo 1 || echo 3)}
export QB_TIMEOUT=${QB_TIMEOUT:-900}
KLIPPER_ROOT=${KLIPPER_ROOT:-$HOME/klipper}
KLIPPER_ROOT=$(cd "$KLIPPER_ROOT" && pwd)
python3 "$HERE/prepare.py" "$KLIPPER_ROOT" "$BUILD"
mkdir -p "$BUILD/include/board"
for h in irq io pgm; do ln -sf "$KLIPPER_ROOT/src/generic/$h.h" "$BUILD/include/board/$h.h"; done
printf '#define __CORTEX_M %s\n' "${ARCH#m}" > "$BUILD/include/board/internal.h"
# STM32F103 (64K+ flash): -O2, not HAVE_LIMITED_CODE_SIZE's -Os.
COMMON="$QB_ARCH_FLAGS -mthumb -O2 -Wall -ffunction-sections -fdata-sections -flto -fwhole-program -fno-use-linker-plugin -g"
HOST_FLAGS="$COMMON -fPIC"
MCU_FLAGS="$COMMON -std=gnu11 -Wold-style-definition -Wtype-limits -fno-delete-null-pointer-checks -flto=auto -ggdb3"
printf '%s\n' "$("$QB_CC" --version | head -1)" "host: $HOST_FLAGS" "mcu: $MCU_FLAGS" > "$BUILD/compiler.txt"
# Keep startup outside whole-program LTO: the vector table is the entry point.
"$QB_CC" $QB_ARCH_FLAGS -mthumb -Os -g -ffunction-sections -fdata-sections -fno-lto -c "$QB/start.c" -o "$BUILD/start.o"
run_benchmark() {
    local kind=$1 v="$BUILD/$1"
    arm-none-eabi-objdump -h -d -C "$v/benchmark.elf" > "$v/disassembly.txt"
    arm-none-eabi-nm -n -C "$v/benchmark.elf" > "$v/symbols.txt"
    local start_ns replay_ns end_ns
    start_ns=$(date +%s%N)
    QB_PC_TRACE="$v/benchmark.pcs" "$QB/run_fast.sh" "$v/benchmark.elf" "$v/benchmark"
    replay_ns=$(date +%s%N)
    python3 "$QB/count.py" "$v/benchmark.elf" - "$v/benchmark.out" --cpu "$ARCH" --ws "$QB_WS" \
        --pc-trace "$v/benchmark.pcs" --flamegraph "$v/flamegraph.html" > "$v/replayed.json"
    end_ns=$(date +%s%N)
    cmp "$v/benchmark.json" "$v/replayed.json"
    printf '{"qemu_collection_ms": %s, "replay_and_flamegraph_ms": %s}\n' \
        "$(( (replay_ns-start_ns)/1000000 ))" "$(( (end_ns-replay_ns)/1000000 ))" > "$v/timings.json"
    local audit=host flags=$HOST_FLAGS
    if [[ $kind != host ]]; then audit=mcu; flags=$MCU_FLAGS; fi
    grep -q "^# klipper $audit audits passed$" "$v/benchmark.out"
    python3 "$QB/report.py" "$v/benchmark.json" --mhz "$([[ $ARCH == m3 ]] && echo 72 || echo 216)" \
        --title "Klipper $kind on $ARCH (host helpers are a porting experiment)" \
        --elf "$v/benchmark.elf" --compiler "$("$QB_CC" --version | head -1) $flags" --output "$v/report.md"
    if [[ ${KEEP_TRACE:-0} != 1 ]]; then rm -f "$v/benchmark.pcs" "$v/benchmark.pcs.divs"; fi
    echo "Wrote $v/report.md and flamegraph.html"
}
mkdir -p "$BUILD/host"
objs=()
for src in trapq itersolve kin_cartesian stepcompress msgblock; do
    "$QB_CC" $HOST_FLAGS -I"$KLIPPER_ROOT/klippy/chelper" -c "$KLIPPER_ROOT/klippy/chelper/$src.c" -o "$BUILD/host/$src.o"
    objs+=("$BUILD/host/$src.o")
done
"$QB_CC" $HOST_FLAGS -I"$KLIPPER_ROOT/klippy/chelper" -I"$BUILD" -c "$HERE/host.c" -o "$BUILD/host/main.o"
"$QB_CC" $HOST_FLAGS -T "$QB/link.ld" -nostartfiles --specs=nano.specs --specs=nosys.specs \
    -Wl,--gc-sections,-Map,"$BUILD/host/benchmark.map" "$BUILD/start.o" "$BUILD/host/main.o" "${objs[@]}" \
    -o "$BUILD/host/benchmark.elf" -lm
run_benchmark host
python3 "$HERE/streams.py" "$BUILD"
for variant in full both-edge; do
    V="$BUILD/$variant"; mkdir -p "$V/include"
    edge=0; [[ $variant != both-edge ]] || edge=1
    printf '#define CONFIG_CLOCK_FREQ 72000000\n#define CONFIG_MACH_AVR 0\n#define CONFIG_INLINE_STEPPER_HACK 1\n#define CONFIG_WANT_STEPPER_OPTIMIZED_BOTH_EDGE %s\n' "$edge" > "$V/include/autoconf.h"
    includes=(-I"$V/include" -I"$HERE/include" -I"$BUILD/include" -I"$KLIPPER_ROOT/src" -I"$BUILD")
    "$QB_CC" $MCU_FLAGS "${includes[@]}" -c "$KLIPPER_ROOT/src/generic/armcm_irq.c" -o "$V/irq.o"
    "$QB_CC" $MCU_FLAGS "${includes[@]}" -DBOTH_EDGE=$edge -c "$HERE/mcu.c" -o "$V/main.o"
    "$QB_CC" $MCU_FLAGS -T "$QB/link.ld" -nostartfiles --specs=nano.specs --specs=nosys.specs \
        -Wl,--gc-sections,-Map,"$V/benchmark.map" "$BUILD/start.o" "$V/main.o" "$V/irq.o" -o "$V/benchmark.elf" -lm
    run_benchmark "$variant"
done
