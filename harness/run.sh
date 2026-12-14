#!/bin/sh
# ELF OUTPUT_PREFIX -> .out (semihosting output), .json (modeled counts).
set -eu
if [ "$#" -ne 2 ]; then echo "usage: $0 ELF OUTPUT_PREFIX" >&2; exit 2; fi
ELF=$1
PREFIX=$2
QB=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -n "${QB_TOOLCHAIN:-}" ]; then export PATH="$QB_TOOLCHAIN:$PATH"; fi
case "${QB_CPU:-m3}" in
  m3) MACHINE=mps2-an385; WS=${QB_WS:-2} ;;
  m4f) MACHINE=mps2-an386; WS=${QB_WS:-3} ;;
  m7) MACHINE=mps2-an500; WS=${QB_WS:-3} ;;
  *) echo 'QB_CPU must be m3, m4f, or m7' >&2; exit 2 ;;
esac
mkdir -p "$(dirname -- "$PREFIX")"
rm -f "$PREFIX.out" "$PREFIX.json" "$PREFIX.divs"
trap '[ -n "${KEEP_LOG:-}" ] || rm -f "$PREFIX.log"' EXIT
run_qemu() {
    timeout "${QB_TIMEOUT:-120}" "${QB_QEMU:-qemu-system-arm}" -M "$MACHINE" \
        -display none -monitor none -serial none \
        -chardev "file,id=semi,path=$PREFIX.out" \
        -semihosting-config enable=on,target=native,chardev=semi \
        -kernel "$ELF" -accel tcg,one-insn-per-tb=on -d exec,nochain -D "$PREFIX.log" "$@"
}
if [ "${QB_CPU:-m3}" = m7 ]; then
    # Only divide callbacks read registers. Text PCs remain an independent
    # execution-path oracle; replay and C aggregation share operand inputs.
    cc -O3 -Wall -Wextra -Werror -shared -fPIC -fvisibility=hidden \
        $(pkg-config --cflags glib-2.0) "$QB/counter_plugin.c" -o "$PREFIX.plugin.so"
    python3 -I "$QB/count.py" "$ELF" - - --cpu m7 --ws "$WS" --export-model "$PREFIX.model"
    run_qemu -plugin "$PREFIX.plugin.so,model=$PREFIX.model,out=$PREFIX.regions,divisions=$PREFIX.divs"
    python3 -I "$QB/count.py" "$ELF" - "$PREFIX.out" --cpu m7 --ws "$WS" \
        --binary "$PREFIX.regions" > "$PREFIX.plugin.json"
    python3 -I "$QB/count.py" "$ELF" "$PREFIX.log" "$PREFIX.out" --cpu m7 --ws "$WS" \
        --division-trace "$PREFIX.divs" > "$PREFIX.json.tmp"
    cmp "$PREFIX.plugin.json" "$PREFIX.json.tmp"
else
    run_qemu
    python3 -I "$QB/count.py" "$ELF" "$PREFIX.log" "$PREFIX.out" \
        --cpu "${QB_CPU:-m3}" --ws "$WS" > "$PREFIX.json.tmp"
fi
mv "$PREFIX.json.tmp" "$PREFIX.json"
