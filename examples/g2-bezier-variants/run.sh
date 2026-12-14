#!/usr/bin/env bash
# Keep all comparison builds separate from the original g2-bezier fixture.
set -euo pipefail
START_NS=$(date +%s%N)
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
ARCH=${1:-all}
case $ARCH in all|m3|m7) ;; *) echo "usage: $0 [all|m3|m7] [OUTPUT_DIRECTORY]" >&2; exit 2;; esac
BUILD=${2:-$ROOT/build/g2-bezier-variants}
mkdir -p "$BUILD"
BUILD=$(cd "$BUILD" && pwd)
ARCHES=($ARCH)
if [[ $ARCH == all ]]; then ARCHES=(m3 m7); fi
for arch in "${ARCHES[@]}"; do
    for variant in original shared-double shared-float; do
        "$HERE/run-one.sh" "$arch" "$variant" "$BUILD/$arch/$variant"
    done
done
python3 "$HERE/compare.py" "$BUILD" "${ARCHES[@]}"
python3 - "$BUILD/timings-all.json" "$START_NS" <<'PY'
import json, pathlib, sys, time
seconds = (time.time_ns() - int(sys.argv[2])) / 1e9
pathlib.Path(sys.argv[1]).write_text(json.dumps({'total_wall_seconds': seconds}, indent=2) + '\n')
print(f'Comparison total wall time: {seconds:.2f} s')
PY
