#!/usr/bin/env bash
# Probe selected drDRO PCs and write a matched hardware/model Markdown report.
set -euo pipefail
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
BOARD=${1:-f446}
case "$BOARD" in
    l152|f446) if (( $# )); then shift; fi ;;
    -h|--help) exec "${PYTHON:-python3}" "$HERE/probe_drdro.py" --help ;;
    *) printf 'expected l152 or f446; use --help for usage\n' >&2; exit 2 ;;
esac
exec "${PYTHON:-python3}" "$HERE/probe_drdro.py" --board "$BOARD" "$@"
