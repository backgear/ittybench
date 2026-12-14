#!/usr/bin/env bash
# Take control of an F103-compatible target: flash, reset, halt; no backup/restore.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
BUILD=${1:?usage: examples/division/device.sh NEW_OUTPUT_DIRECTORY [DAP_ID]}
if [[ -e $BUILD ]]; then echo 'output directory must be new' >&2; exit 2; fi
mkdir -p "$BUILD"
BUILD=$(cd "$BUILD" && pwd)
pio run -d "$HERE" -e m3_f103 > "$BUILD/build.log" 2>&1
export QB_TOOLCHAIN=${QB_TOOLCHAIN:-$HOME/.platformio/packages/toolchain-gccarmnoneeabi/bin}
QB_WS=0 "$HERE/run.sh" m3 "$BUILD/model" > "$BUILD/model-run.log"
EXTRA=()
if [[ $# -ge 2 ]]; then EXTRA+=(--dap-id "$2"); fi
python3 "$ROOT/harness/device/normal.py" "$HERE/.pio/build/m3_f103/firmware.elf" \
    --board f103 --count 16 --runs 3 --flash \
    --output "$BUILD/hardware" "${EXTRA[@]}" \
    --source "$HERE/main.c" "$HERE/platformio.ini" "$HERE/run.sh" "$HERE/device.sh" "$HERE/scaling.py"
python3 "$ROOT/harness/device/compare_normal.py" \
    --normal "$BUILD"/hardware/normal-0*.json --model "$BUILD/model/benchmark.json" \
    --output "$BUILD/comparison" > "$BUILD/comparison-run.log"
python3 "$HERE/scaling.py" "$BUILD/comparison/comparison.json" --output "$BUILD/scaling.md"
printf 'Captured normal timings and scaling report under %s\n' "$BUILD"
