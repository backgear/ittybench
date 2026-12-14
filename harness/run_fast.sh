#!/bin/sh
# Same instruction/cycle model as run.sh; aggregate inside QEMU instead of
# writing billions of text trace lines. No workload sampling or memoization.
set -eu
if [ "$#" -ne 2 ]; then echo "usage: $0 ELF OUTPUT_PREFIX" >&2; exit 2; fi
QB=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -n "${QB_TOOLCHAIN:-}" ]; then export PATH="$QB_TOOLCHAIN:$PATH"; fi
case "${QB_CPU:-m3}" in
  m3) MACHINE=mps2-an385; WS=${QB_WS:-2} ;;
  m4f) MACHINE=mps2-an386; WS=${QB_WS:-3} ;;
  m7) MACHINE=mps2-an500; WS=${QB_WS:-3} ;;
  *) echo 'QB_CPU must be m3, m4f, or m7' >&2; exit 2 ;;
esac
mkdir -p "$(dirname -- "$2")"
rm -f "$2.out" "$2.json" "$2.regions" "$2.json.tmp"
cc -O3 -Wall -Wextra -Werror -shared -fPIC -fvisibility=hidden \
  $(pkg-config --cflags glib-2.0) "$QB/counter_plugin.c" -o "$2.plugin.so"
python3 -I "$QB/count.py" "$1" - - --cpu "${QB_CPU:-m3}" --ws "$WS" --export-model "$2.model"
timeout "${QB_TIMEOUT:-900}" "${QB_QEMU:-qemu-system-arm}" -M "$MACHINE" \
  -display none -monitor none -serial none \
  -chardev "file,id=semi,path=$2.out" \
  -semihosting-config enable=on,target=native,chardev=semi \
  -kernel "$1" -accel tcg,one-insn-per-tb=on \
  -plugin "$2.plugin.so,model=$2.model,out=$2.regions,divisions=${QB_PC_TRACE:-$2}.divs${QB_PC_TRACE:+,trace=$QB_PC_TRACE}"
python3 -I "$QB/count.py" "$1" - "$2.out" --cpu "${QB_CPU:-m3}" --ws "$WS" --binary "$2.regions" > "$2.json.tmp"
mv "$2.json.tmp" "$2.json"
