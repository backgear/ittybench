#!/usr/bin/env bash
# Take control of an F103: compare matching flash/SRAM code, with no backup/restore.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
BUILD=${1:?usage: examples/division/sram.sh NEW_OUTPUT_DIRECTORY [DAP_ID]}
if [[ -e $BUILD ]]; then echo 'output directory must not already exist' >&2; exit 2; fi
mkdir -p "$BUILD"
BUILD=$(cd "$BUILD" && pwd)
pio run -d "$HERE" -e m3_f103_sram > "$BUILD/build.log" 2>&1
export QB_TOOLCHAIN=${QB_TOOLCHAIN:-$HOME/.platformio/packages/toolchain-gccarmnoneeabi/bin}
export QB_CPU=m3 QB_WS=0
source "$ROOT/harness/env.sh"
mkdir "$BUILD/model"
qb_link "$BUILD/model/benchmark.elf" "$HERE/placement.c" "$HERE/placement_kernels.S"
QB_PC_TRACE="$BUILD/model/benchmark.pcs" "$QB/run_fast.sh" "$BUILD/model/benchmark.elf" "$BUILD/model/benchmark"
grep -q '^# placement audits passed' "$BUILD/model/benchmark.out"
python3 "$QB/count.py" "$BUILD/model/benchmark.elf" - "$BUILD/model/benchmark.out" \
    --cpu m3 --ws 0 --pc-trace "$BUILD/model/benchmark.pcs" \
    --flamegraph "$BUILD/model/flamegraph.html" > "$BUILD/model/replayed.json"
cmp "$BUILD/model/benchmark.json" "$BUILD/model/replayed.json"
EXTRA=()
if [[ $# -ge 2 ]]; then EXTRA+=(--dap-id "$2"); fi
python3 "$ROOT/harness/device/normal.py" "$HERE/.pio/build/m3_f103_sram/firmware.elf" \
    --board f103 --count 120 --runs 3 --flash --output "$BUILD/hardware" "${EXTRA[@]}" \
    --source "$HERE/placement.c" "$HERE/placement_kernels.S" "$HERE/platformio.ini" "$HERE/sram.sh"
python3 "$ROOT/harness/device/compare_normal.py" \
    --normal "$BUILD"/hardware/normal-0*.json --model "$BUILD/model/benchmark.json" \
    --output "$BUILD/comparison" > "$BUILD/comparison-run.log"
printf 'Saved flash/SRAM captures and model comparison under %s\n' "$BUILD"
