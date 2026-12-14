#!/usr/bin/env bash
# Build one small fixture and retain the trace behind its per-input estimates.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
export QB_CPU=${1:-m3}
BUILD=${2:-$ROOT/build/division/$QB_CPU}
mkdir -p "$BUILD"
BUILD=$(cd "$BUILD" && pwd)
source "$ROOT/harness/env.sh"
if [[ $QB_CPU == m3 ]]; then DEFAULT_WS=1; else DEFAULT_WS=3; fi
export QB_WS=${QB_WS:-$DEFAULT_WS}
qb_link "$BUILD/benchmark.elf" "$HERE/main.c"
QB_PC_TRACE="$BUILD/benchmark.pcs" "$QB/run_fast.sh" "$BUILD/benchmark.elf" "$BUILD/benchmark"
grep -q '^# division audits passed' "$BUILD/benchmark.out"
python3 "$QB/count.py" "$BUILD/benchmark.elf" - "$BUILD/benchmark.out" \
    --cpu "$QB_CPU" --ws "$QB_WS" --pc-trace "$BUILD/benchmark.pcs" \
    --flamegraph "$BUILD/flamegraph.html" > "$BUILD/replayed.json"
cmp "$BUILD/benchmark.json" "$BUILD/replayed.json"
python3 - "$BUILD/benchmark.json" <<'PY'
import json
import sys
groups = json.load(open(sys.argv[1]))
pairs = ((1, 1), (255, 3), (65535, 7), (0xffffffff, 3))
print('QEMU instruction counts; cycles and cycles/instruction are model estimates, not hardware readings.')
print('fixture            sample   numerator  denominator  instructions    cycles  cycles/insn')
for fixture, group in groups.items():
    assert group['n'] == len(group['series']) == len(pairs)
    if fixture != 'division':
        print()
    for index, ((numerator, denominator), row) in enumerate(zip(pairs, group['series'])):
        instructions, _, cycles, _ = row
        assert instructions > 0
        print(f'{fixture:17s}  {index:6d}  {numerator:10d}  {denominator:11d}  '
              f'{instructions:12d}  {cycles:8.2f}  {cycles/instructions:11.4f}')
print('Zero repeats measures loop setup/exit and measurement overhead.')
PY
printf 'Saved ELF, PC trace, model inputs, and results under %s\n' "$BUILD"
