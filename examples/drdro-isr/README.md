# Profile the drDRO motion ISR on three cores

Run the actual drDRO `SynchroRefreshTimerIsr()` without booting the firmware,
starting an RTOS, or emulating STM32 peripherals. This example includes a frozen
firmware snapshot, so it needs no drDRO checkout or PlatformIO installation.

From the ittybench root:

```sh
./examples/drdro-isr/run.sh            # M3, F411/M4F, and H723/M7
./examples/drdro-isr/run.sh m4f        # just one core
./examples/drdro-isr/run.sh all /tmp/drdro-isr
```

Open these self-contained HTML files:

- `build/drdro-isr/m3/flamegraph.html`
- `build/drdro-isr/m4f/flamegraph.html`
- `build/drdro-isr/m7/flamegraph.html`

Each directory also contains an ELF, linker map, disassembly, symbol table,
PC trace, JSON counters, and Markdown report. Every run checks that trace replay
reproduces the plugin's JSON exactly and that the fixture's motion assertions
pass. With a single architecture, an optional second argument is its output
directory; with `all`, it is the parent of the three architecture directories.

## Use current firmware instead of the snapshot

```sh
DRDRO_ROOT="$HOME/dro/stm32" ./examples/drdro-isr/run.sh
```

This compiles that checkout's `app/src/Ramps.c` against its own `app/include/`
and `shared/` headers, using this example's fake HAL and CMSIS surface. Future
firmware changes may need corresponding fixture or mock changes. No firmware
startup or task functions are implemented; garbage collection must discard them.

The frozen `firmware/` files and `mocks/cmsis_os2.h` came from
`bartei/drdro-firmware-f4` at revision
`e220bb11af54d2cc661254cbc5445acae92d03ba`. Original source notices are retained.
`snapshot.json` records the original paths and SHA-256 digests. `main.c`,
`link.ld`, and the HAL mock were developed for this standalone experiment.

## What the fixture does

Five groups each measure 64 direct ISR calls: disabled mode, fractional 1/3
encoder sync, indexing acceleration and speed limiting, negative jog, and jog
stopping. Setup and assertions stay outside the measured regions. These checks
do not establish physical motion safety or measure interrupt entry/exit costs.

Four fake volatile timer counters supply encoder inputs. GPIO BSRR writes execute
but do not retain a pulse history. DWT stays zero; the fixture seeds the previous
timestamp before each call to produce a 1 ms motion interval using the firmware's
existing 100 MHz arithmetic. That synthetic interval controls motion inputs, not
benchmark costs. Ratio denominators and the cadence divisor stay nonzero.

The linker copies `.RamFunc` into RAM with initialized data. A dummy byte plus
alignment keeps `_sdata` distinct from the ISR symbol so the flamegraph names the
function correctly. The executable data segment produces a benign RWX linker
warning in this fixture.

## Interpret the estimates

All builds use `-Os`, no LTO. The shipping firmware uses `-Ofast`.

- M3 uses soft float, the M3 cost model, and one modeled flash wait state.
- M4F uses hardware float, the F411 profile, and three modeled flash wait states.
  The model includes explicit FPU costs, ART-like caches, and SRAM fetch penalties.
- M7 uses `fpv5-d16`, the H723 profile, three modeled flash wait states, and an
  assumed 550 MHz clock for time conversion. It assumes cached AXI-SRAM code,
  not ITCM, and omits dual issue. QEMU's `0x20000000` code is a logical AXI-SRAM
  proxy, **not** a proposed H723 DTCM execution address.

The QEMU M3 and M4F reports convert cycles at 100 MHz; the L152 hardware record
uses its actual 32 MHz clock. All targets keep the same synthetic motion inputs.
The models are not hardware-calibrated or WCET bounds.
See [the cycle-model comparison](../../docs/cycle_model_comparison.md) for cost/cache
assumptions. `QB_WS`, `QB_TOOLCHAIN`, `QB_QEMU`, and `QB_TIMEOUT` work as described
in the main README; one `QB_WS` override applies to all selected cores.

[`TIMINGS.md`](TIMINGS.md) records measured, estimated, and estimated upper cycles
for the L152 and F446, with an automated ST-LINK/GDB rerun. Variable-latency costs
aim to lean slightly high, but none of these profiles models the load/store bus.
Consequently `memcpy` and other memory-heavy regions can underestimate; even an
estimated upper bound can miss hardware. A conservative arithmetic allowance is
not a guarantee for the whole ISR or its SRAM traffic.

[`MISMATCH.md`](MISMATCH.md) shows how to probe arbitrary ISR PCs in a named
scenario, including the RAM software-breakpoint support. The F446 probes localize
its conservative error to the encoder and FP sections. The historical replay-only
SRAM-fetch experiment explains most of the saved L152 underestimate without a
fitted scale factor. The current default M3 model also accounts for SRAM fetches,
using a separate sequential-fetch and contention proxy; the saved comparisons
retain their original model revision.
