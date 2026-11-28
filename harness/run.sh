#!/bin/sh
# ELF OUTPUT_PREFIX -> .out (semihosting output), .json (modeled counts).
set -eu
if [ "$#" -ne 2 ]; then echo "usage: $0 ELF OUTPUT_PREFIX" >&2; exit 2; fi
QB=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -n "${QB_TOOLCHAIN:-}" ]; then export PATH="$QB_TOOLCHAIN:$PATH"; fi
# A model parameter, not a change to simulated or physical flash registers.
case "${QB_CPU:-m3}" in
  m3) MACHINE=mps2-an385; WS=${QB_WS:-2} ;;
  m4f) MACHINE=mps2-an386; WS=${QB_WS:-3} ;;
  m7) MACHINE=mps2-an500; WS=${QB_WS:-3} ;;
  *) echo 'QB_CPU must be m3, m4f, or m7' >&2; exit 2 ;;
esac
mkdir -p "$(dirname -- "$2")"
rm -f "$2.out" "$2.json"
trap '[ -n "${KEEP_LOG:-}" ] || rm -f "$2.log"' EXIT
# Propagate timeout, fault, and simulator failures; never publish partial counts.
timeout "${QB_TIMEOUT:-120}" "${QB_QEMU:-qemu-system-arm}" -M "$MACHINE" \
    -display none -monitor none -serial none \
    -chardev "file,id=semi,path=$2.out" \
    -semihosting-config enable=on,target=native,chardev=semi \
    -kernel "$1" -accel tcg,one-insn-per-tb=on -d exec,nochain -D "$2.log"
python3 -I "$QB/count.py" "$1" "$2.log" "$2.out" --cpu "${QB_CPU:-m3}" --ws "$WS" > "$2.json.tmp"
mv "$2.json.tmp" "$2.json"
