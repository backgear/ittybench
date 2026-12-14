# Separate normal execution costs from debug-step costs

Run the same tiny kernels normally and with GDB instruction stepping. This
checks whether summed CYCCNT step deltas retain flash wait states, branch refill
costs, and store-completion costs. It does not assume that stepping always adds
an overhead: debug state can hide some work and expose other startup costs.

## Kernels

Each flash/SRAM pair has identical instruction bytes. The SRAM copies live in
`.RamFunc`, which the CMSIS startup copies with initialized data.

| Kernel | Work | Expected result |
|---|---|---:|
| empty | Set a return value and return | 0 |
| alu | 128 unrolled increments | 128 |
| branch | 32 iterations, forward branch and conditional back edge | 32 |
| store | 128 writes to one SRAM word, DSB, readback | 90 |

The store stream deliberately targets ordinary SRAM, not a peripheral or a
wait-stated external device. One-cycle buffered stores there need not imply
one-cycle completion elsewhere. DSB forces completion before readback; a DSB
observed after a debug halt can encounter a buffer that already drained.

The marker interval includes a common C wrapper, call, and result store. The
runner also sums step deltas only inside each kernel. Subtracting a matching
empty-case **duration** reduces wrapper costs, but is not an exact proof of a
pipeline component's latency. Never subtract timestamps belonging to different
resets.

## Four profiles

All profiles use the same configured 8 MHz ST-LINK OSC_IN source in HSE bypass
mode, voltage range 1, and unity AHB/APB prescalers.

| Environment | Core clock | Flash wait states | Flash I/D caches and prefetch |
|---|---:|---:|---|
| `l431_80_cache` | 80 MHz | 4 | on |
| `l431_80_uncached` | 80 MHz | 4 | off |
| `l431_16_cache` | 16 MHz | 0 | on |
| `l431_16_uncached` | 16 MHz | 0 | off |

The 80 MHz PLL uses 4 MHz × 40 / 2. The 16 MHz PLL uses 4 MHz × 16 / 4, keeping
its VCO at 64 MHz. This avoids changing oscillator sources between clock tests.

## Run

Build first; this command does not touch hardware:

```sh
pio run -d examples/cyccnt-checks \
    -e l431_80_cache -e l431_80_uncached \
    -e l431_16_cache -e l431_16_uncached
```

The following command **flashes four test images onto the connected L431**:

```sh
python3 harness/device/step_checks.py \
    --build examples/cyccnt-checks/.pio/build \
    --output build/l431-step-checks --runs 3 \
    --restore build/cyccnt-step-l431-hse/firmware.elf
```

The output directory must be new. The runner checks device ID `0x435` before
flashing, snapshots each image, and verifies identical flash/SRAM kernel bytes.
It collects three marker-only and three step runs per case, resetting between
runs. It checks the clock/cache registers, each selected result, and the whole
fixture's successful exit. Step runs also check that CYCCNT is stationary during
a 100 ms halt. No constant subtraction is applied.

`index.html` and `plan.json` update after each step run. The raw JSONL, TSV,
firmware images, GDB scripts, and debugger logs remain available. A successful
experiment restores and verifies `--restore`, if supplied. On failure, inspect
`plan.json` and the logs before choosing whether to restore; do not assume the
original image is still running.
