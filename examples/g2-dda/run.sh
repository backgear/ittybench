#!/usr/bin/env bash
set -euo pipefail
START_NS=$(date +%s%N)
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
ARCH=${1:-all}
case $ARCH in all|m3|m7) ;; *) echo "usage: $0 [all|m3|m7] [OUTPUT_DIRECTORY]" >&2; exit 2;; esac
BUILD=${2:-$ROOT/build/g2-dda}
mkdir -p "$BUILD"
BUILD=$(cd "$BUILD" && pwd)
if [[ $ARCH == all ]]; then
    for arch in m3 m7; do "$HERE/run.sh" "$arch" "$BUILD/$arch"; done
    exit
fi
if [[ $# -lt 2 ]]; then BUILD="$BUILD/$ARCH"; mkdir -p "$BUILD"; fi
export QB_CPU=$ARCH
source "$ROOT/harness/env.sh"
export QB_WS=${QB_WS:-$([[ $ARCH == m3 ]] && echo 1 || echo 3)}
G2_ROOT=${G2_ROOT:-$HOME/g2}
python3 "$HERE/extract.py" "$G2_ROOT" "$BUILD"
CXX=${QB_CXX:-arm-none-eabi-g++}
# g2core/Makefile: -Os; Motate arch/arm.mk: C++17, no RTTI/exceptions,
# strict volatile bitfields. No USE_LTO=1 in the default build. Do not use -O3.
CXXFLAGS="$QB_CFLAGS -std=gnu++17 -fno-rtti -fno-exceptions -fstrict-volatile-bitfields -fdiagnostics-show-option"
"$QB_CC" $QB_CFLAGS -c "$QB/start.c" -o "$BUILD/start.o"
"$CXX" $CXXFLAGS -Wall -Wextra -Werror -I"$BUILD" -I"$HERE" \
    -T "$HERE/link.ld" -nostartfiles --specs=nano.specs -Wl,--gc-sections \
    -Wl,-Map,"$BUILD/benchmark.map" "$BUILD/start.o" "$HERE/main.cpp" \
    "$BUILD/unrolled.cpp" "$BUILD/loop.cpp" -o "$BUILD/benchmark.elf"
printf '%s\n' "$("$CXX" --version | head -1)" "$CXXFLAGS" > "$BUILD/compiler.txt"
arm-none-eabi-objdump -h -d -C "$BUILD/benchmark.elf" > "$BUILD/disassembly.txt"
arm-none-eabi-nm -n -C "$BUILD/benchmark.elf" > "$BUILD/symbols.txt"
COLLECT_NS=$(date +%s%N)
QB_PC_TRACE="$BUILD/benchmark.pcs" "$QB/run_fast.sh" "$BUILD/benchmark.elf" "$BUILD/benchmark"
REPLAY_NS=$(date +%s%N)
python3 "$QB/count.py" "$BUILD/benchmark.elf" - "$BUILD/benchmark.out" \
    --cpu "$ARCH" --ws "$QB_WS" --pc-trace "$BUILD/benchmark.pcs" \
    --flamegraph "$BUILD/flamegraph.html" > "$BUILD/replayed.json"
REPLAY_END_NS=$(date +%s%N)
cmp "$BUILD/benchmark.json" "$BUILD/replayed.json"
grep -q '^# DDA audits passed' "$BUILD/benchmark.out"
python3 "$QB/report.py" "$BUILD/benchmark.json" --mhz 100 \
    --title "g2 DDA: $ARCH, six step/dir mock motors, SRAM ISR" --elf "$BUILD/benchmark.elf" \
    --compiler "$("$CXX" --version | head -1) $CXXFLAGS" --output "$BUILD/report.md"
python3 - "$BUILD/timings.json" "$START_NS" "$COLLECT_NS" "$REPLAY_NS" "$REPLAY_END_NS" <<'PY'
import json, pathlib, sys, time
path, start, collect, replay, replay_end = sys.argv[1:]
start, collect, replay, replay_end = map(int, (start, collect, replay, replay_end))
data = {'total_seconds': (time.time_ns() - start) / 1e9,
        'qemu_collection_seconds': (replay - collect) / 1e9,
        'replay_and_flamegraph_seconds': (replay_end - replay) / 1e9}
pathlib.Path(path).write_text(json.dumps(data, indent=2) + '\n')
print('Wall time: ' + ', '.join(f'{k}={v:.2f}' for k, v in data.items()))
PY
printf 'Wrote %s/report.md and flamegraph.html\n' "$BUILD"
