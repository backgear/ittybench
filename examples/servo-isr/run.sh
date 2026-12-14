#!/usr/bin/env bash
# Shared build driver; the two examples contain independent planner sources.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
VARIANT=${1:?usage: examples/servo-isr/run.sh before|after [OUTPUT_DIRECTORY]}
case "$VARIANT" in before|after) ;; *) echo 'expected before or after' >&2; exit 2;; esac
BUILD=${2:-$ROOT/build/servo-isr/$VARIANT}
mkdir -p "$BUILD"
BUILD=$(cd "$BUILD" && pwd)
source "$ROOT/harness/env.sh"
if [[ $QB_CPU == m3 ]]; then DEFAULT_WS=1; else DEFAULT_WS=3; fi
export QB_WS=${QB_WS:-$DEFAULT_WS}
SOURCES=("$HERE/$VARIANT/main.c")
if [[ $VARIANT == after ]]; then SOURCES+=("$HERE/after/src/"*.c); fi
qb_link "$BUILD/benchmark.elf" -I"$HERE/common" "${SOURCES[@]}"
if [[ ${QB_DEVICE_CHECK:-0} == 1 ]]; then
    # Board validation needs counters, not a full instruction-level flamegraph.
    "$QB/run_fast.sh" "$BUILD/benchmark.elf" "$BUILD/benchmark"
else
    QB_PC_TRACE="$BUILD/benchmark.pcs" "$QB/run_fast.sh" "$BUILD/benchmark.elf" "$BUILD/benchmark"
    python3 "$QB/count.py" "$BUILD/benchmark.elf" - "$BUILD/benchmark.out" \
        --cpu "$QB_CPU" --ws "$QB_WS" --pc-trace "$BUILD/benchmark.pcs" \
        --flamegraph "$BUILD/flamegraph.html" > "$BUILD/replayed.json"
    cmp "$BUILD/benchmark.json" "$BUILD/replayed.json"
fi
python3 "$QB/report.py" "$BUILD/benchmark.json" --mhz 32 \
    --title "random-short-retarget: $VARIANT" --elf "$BUILD/benchmark.elf" \
    --compiler "$("$QB_CC" --version | head -1) $QB_CFLAGS" --output "$BUILD/report.md"
python3 - "$ROOT" "$BUILD" "$VARIANT" <<'PY'
import hashlib
import json
from pathlib import Path
import re
import sys
root, build = map(Path, sys.argv[1:3])
variant = sys.argv[3]
result = json.loads((build/'benchmark.json').read_text())
if set(result) != {'random-short-retarget-'+variant} or next(iter(result.values()))['n'] != 256:
    raise SystemExit('incomplete random-short-retarget workload')
digests = re.findall(r'^# digest (\d+)$', (build/'benchmark.out').read_text(), re.M)
if len(digests) != 1:
    raise SystemExit('missing completed audit/digest marker')
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
inputs = [p for folder in (root/'harness', root/'examples/servo-isr/common', root/'examples/servo-isr'/variant)
          for p in folder.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
manifest = dict(variant=variant, samples=256, digest=int(digests[0]),
                elf_sha256=sha(build/'benchmark.elf'),
                sources={str(p.relative_to(root)): sha(p) for p in sorted(inputs)})
(build/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
PY
printf 'Wrote %s/benchmark.json and report.md\n' "$BUILD"
