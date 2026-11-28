# Source from bash. The caller supplies a toolchain on PATH or QB_TOOLCHAIN.
QB=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
if [[ -n ${QB_TOOLCHAIN:-} ]]; then export PATH="$QB_TOOLCHAIN:$PATH"; fi
QB_CC=${QB_CC:-arm-none-eabi-gcc}
# Target profiles select approximate cost models, not measured CPU timings.
QB_CPU=${QB_CPU:-m3}
case "$QB_CPU" in
    m3) QB_ARCH_FLAGS='-mcpu=cortex-m3 -mfloat-abi=soft' ;;
    m4f) QB_ARCH_FLAGS='-mcpu=cortex-m4 -mfpu=fpv4-sp-d16 -mfloat-abi=hard' ;;
    m7) QB_ARCH_FLAGS='-mcpu=cortex-m7 -mfpu=fpv5-d16 -mfloat-abi=hard' ;;
    *) echo "unsupported QB_CPU: $QB_CPU (expected m3, m4f, or m7)" >&2; return 2 ;;
esac
QB_CFLAGS="$QB_ARCH_FLAGS -mthumb -Os -g -fno-lto -ffunction-sections -fdata-sections"
qb_link() {
    local out=$1
    shift
    "$QB_CC" $QB_CFLAGS -T "$QB/link.ld" -nostartfiles --specs=nano.specs \
        -Wl,--gc-sections "$QB/start.c" "$@" -o "$out" -lm
}
