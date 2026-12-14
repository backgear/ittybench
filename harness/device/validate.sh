#!/usr/bin/env bash
# Measure the connected board and regenerate both examples' timing records.
set -euo pipefail
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
BOARD=${1:-l152}
case "$BOARD" in
    l152|f446) if (( $# )); then shift; fi ;;
    -h|--help)
        printf 'usage: %s [l152|f446] [--reuse-models|--render-only]\n' "$0"
        exit 0 ;;
    *) printf 'expected l152 or f446; use --help for usage\n' >&2; exit 2 ;;
esac
exec "${PYTHON:-python3}" "$HERE/validate.py" --board "$BOARD" "$@"
