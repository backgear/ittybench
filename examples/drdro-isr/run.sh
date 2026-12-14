#!/usr/bin/env bash
# Run a frozen drDRO ISR snapshot, or the same fixture against a live checkout.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
ARCH=${1:-all}
case $ARCH in all|m3|m4f|m7) ;; *) echo "usage: $0 [all|m3|m4f|m7] [OUTPUT_DIRECTORY]" >&2; exit 2;; esac
BUILD=${2:-$ROOT/build/drdro-isr}
mkdir -p "$BUILD"
BUILD=$(cd "$BUILD" && pwd)
if [[ $ARCH == all ]]; then
    for arch in m3 m4f m7; do "$HERE/run.sh" "$arch" "$BUILD/$arch"; done
    exit
fi
# A single-target default matches the corresponding directory from an all run.
if [[ $# -lt 2 ]]; then BUILD="$BUILD/$ARCH"; mkdir -p "$BUILD"; fi
INCLUDES=(-I"$HERE/mocks")
if [[ -n ${DRDRO_ROOT:-} ]]; then
    SOURCE="$DRDRO_ROOT/app/src/Ramps.c"
    INCLUDES+=(-I"$DRDRO_ROOT/app/include" -I"$DRDRO_ROOT/shared")
else
    SOURCE="$HERE/firmware/Ramps.c"
    INCLUDES+=(-I"$HERE/firmware")
fi
export QB_CPU=$ARCH
source "$ROOT/harness/env.sh"
LABEL='M3/soft-float experiment'
DEFAULT_WS=1
MHZ=100
if [[ $ARCH == m4f ]]; then
    LABEL='STM32F411/M4F estimated costs (uncalibrated)'
    DEFAULT_WS=3
elif [[ $ARCH == m7 ]]; then
    LABEL='STM32H723/M7 cached AXI-SRAM estimate (uncalibrated)'
    DEFAULT_WS=3
    MHZ=550
fi
export QB_WS=${QB_WS:-$DEFAULT_WS}
"$QB_CC" $QB_CFLAGS -Wall -Wextra -Werror "${INCLUDES[@]}" \
    -T "$HERE/link.ld" -nostartfiles --specs=nano.specs -Wl,--gc-sections \
    -Wl,-Map,"$BUILD/benchmark.map" \
    "$QB/start.c" "$HERE/main.c" "$SOURCE" -o "$BUILD/benchmark.elf" -lm
arm-none-eabi-objdump -h -d "$BUILD/benchmark.elf" > "$BUILD/disassembly.txt"
arm-none-eabi-nm -n "$BUILD/benchmark.elf" > "$BUILD/symbols.txt"
if [[ ${QB_DEVICE_CHECK:-0} == 1 ]]; then
    "$QB/run_fast.sh" "$BUILD/benchmark.elf" "$BUILD/benchmark"
else
    QB_PC_TRACE="$BUILD/benchmark.pcs" "$QB/run_fast.sh" "$BUILD/benchmark.elf" "$BUILD/benchmark"
    python3 "$QB/count.py" "$BUILD/benchmark.elf" - "$BUILD/benchmark.out" \
        --cpu "$ARCH" --ws "$QB_WS" --pc-trace "$BUILD/benchmark.pcs" \
        --flamegraph "$BUILD/flamegraph.html" > "$BUILD/replayed.json"
    cmp "$BUILD/benchmark.json" "$BUILD/replayed.json"
fi
grep -q '^# motion audits passed' "$BUILD/benchmark.out"
python3 "$QB/report.py" "$BUILD/benchmark.json" --mhz "$MHZ" \
    --title "drDRO ISR: $LABEL" --elf "$BUILD/benchmark.elf" \
    --compiler "$("$QB_CC" --version | head -1) $QB_CFLAGS" --output "$BUILD/report.md"
printf 'Wrote %s/benchmark.json and report.md\n' "$BUILD"
