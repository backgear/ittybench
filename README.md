# ittybench

ittybench shows where bare-metal code spends its instructions and modeled
cycles. It runs marked regions under QEMU, counts their executed instructions,
and produces cycle estimates and interactive instruction-level flamegraphs.

The default target is **Cortex-M3**, using QEMU's `mps2-an385` machine.
Optional **Cortex-M4F** and **Cortex-M7** builds run on `mps2-an386` and
`mps2-an500`, with approximate STM32F411 and STM32H723 cost/cache profiles.
This is not a general CPU timing simulator or an STM32 peripheral emulator.
The trace records execution; a separate model assigns costs. See
[`docs/cycle_model_comparison.md`](docs/cycle_model_comparison.md)
for assumptions and limitations.

## Run the before/after examples

The [`servo-isr` example](examples/servo-isr/) plans the same 256 deterministic
`random-short-retarget` inputs with two solvers:

- [`before/`](examples/servo-isr/before/): frozen double-precision planner with
  unconditional 48-step bisection.
- [`after/`](examples/servo-isr/after/): optimized planner with Newton/root helpers.

Both run untimed finite-value, continuity, and jerk audits. Only the call to
prepare a trajectory is counted. These are simulated planner experiments, not
bench-validated motion-control firmware or physical safety tests.

You need:

- Bash and Python 3.8+ (Python code uses only the standard library).
- `arm-none-eabi-gcc`, `arm-none-eabi-nm`, and `arm-none-eabi-objdump`, with
  newlib including `nano.specs`.
- `qemu-system-arm` with `mps2-an385`, plugins, and
  `-accel tcg,one-insn-per-tb=on` support.
- A host C compiler, `pkg-config`, GLib development headers, and
  `qemu-plugin.h` matching the installed QEMU plugin API.

Put the Arm GNU toolchain on `PATH`, or point `QB_TOOLCHAIN` at its `bin`
directory. No PlatformIO installation or parent checkout is required. The
extracted examples were checked with GCC Arm 7.2.1, `-Os`, no LTO; compiler
versions change generated code and counts.

```sh
# Optional if the toolchain is already on PATH:
export QB_TOOLCHAIN=/path/to/toolchain/bin

./examples/servo-isr/before/run.sh
./examples/servo-isr/after/run.sh
python3 examples/servo-isr/compare.py

# Open these with a browser:
# build/servo-isr/before/flamegraph.html
# build/servo-isr/after/flamegraph.html
```

Each run writes an ELF, semihost output, counters, PC trace, JSON summary,
source-hash manifest, Markdown report, and self-contained HTML. Trace replay
must reproduce the plugin's JSON exactly before the runner succeeds. The
before example takes longer because it executes the unoptimized solver.
PC traces can consume hundreds of megabytes; delete `build/` to remove outputs.
Pass an output directory to either example's `run.sh` to keep another run.

M3 examples default to **one modeled flash wait state**; F411 and H723 profiles
default to three. `QB_WS=0..7` changes the model, not actual flash registers. `QB_TIMEOUT` controls the
QEMU timeout (900 seconds by default); `QB_QEMU` selects its executable.
Existing `QB_*` names are retained from the extracted harness.

## Run the drDRO ISR on three cores

The self-contained [`drdro-isr` example](examples/drdro-isr/) exercises the real
drDRO motion ISR with deterministic fake encoder inputs and motion assertions.
No firmware checkout or PlatformIO build is required.

```sh
./examples/drdro-isr/run.sh             # M3, F411/M4F, and H723/M7
# Open build/drdro-isr/{m3,m4f,m7}/flamegraph.html
```

It includes a frozen firmware snapshot; set `DRDRO_ROOT` to test a live checkout.
See its README for the measured scenarios, output paths, and timing limitations.

## Compare g2's DDA and quintic Bezier on M3 and M7

These examples use g2's default `-Os` and Motate C++ flags, audit the results,
record wall time, and generate flamegraphs. Their QEMU runners need no PlatformIO.

- [`g2-dda`](examples/g2-dda/): compare the unrolled DDA ISR with its commented
  loop, using six mock step/dir motors and an SRAM ISR.
- [`g2-bezier`](examples/g2-bezier/): measure quintic forward-difference
  initialization and stepping, preserving the source's double literals.
- [`g2-bezier-variants`](examples/g2-bezier-variants/): compare the original
  initializer with shared-double and float-only velocity-difference formulas.
  Disassembly checks verify runtime FP work; extended QEMU audits check precision.
- [`g2-planner`](examples/g2-planner/): run the whole planner (queueing, back-
  and forward planning, segment execution) over a square and a serpentine, with
  and without the junction-cache fix and the deceleration-hint guard.

```sh
G2_ROOT=~/g2 ./examples/g2-dda/run.sh
G2_ROOT=~/g2 ./examples/g2-bezier/run.sh
G2_ROOT=~/g2 ./examples/g2-bezier-variants/run.sh
G2_ROOT=~/g2 ./examples/g2-planner/run.sh     # also writes build/g2-planner/compare.md
# Open build/g2-{dda,bezier}/{m3,m7}/flamegraph.html
# Or build/g2-bezier-variants/{m3,m7}/{original,shared-double,shared-float}/flamegraph.html
```

See each example README for its mock boundaries and precision checks. Modeled
costs, including `g2-planner`'s, are not complete firmware latency or calibrated SAMS70 hardware timings.

## Exercise Marlin planning and stepping on M3 and M7

[`examples/marlin`](examples/marlin/) runs native lookahead, acceleration-profile
calculation, Bresenham pulse generation, block scheduling, and ARM fixed-point
Bézier evaluation from a live Marlin checkout. It follows the unified STM32 HAL's
`-Os` settings and builds both conventional and S-curve acceleration.

```sh
MARLIN_ROOT=~/marlin ./examples/marlin/run.sh
# Open build/marlin/comparison.md
# Flamegraphs: build/marlin/{m3,m7}/{trapezoid,s-curve}/flamegraph.html
```

Marlin and g2-planner now use the same square/rounded-serpentine generators in
[`workloads/`](workloads/). The Marlin serpentine test streams all 55 moves and
checks every quantized block endpoint. Its adapter supplies prepared junction
limits; GPIO, pulse delays, and endstops are stubbed. These are modeled kernel
costs, not full firmware latency or directly comparable whole-planner results.

## Exercise Klipper's motion pipeline on M3 and M7

The [`klipper` example](examples/klipper/) uses a live checkout to run Python
look-ahead, port its host C step-generation/compression helpers to Arm, and replay
the resulting commands through the real MCU scheduler and stepper code. It
checks square, serpentine, and short XYZ paths, with traditional pulses and
optimized both-edge stepping.

```sh
KLIPPER_ROOT=~/klipper ./examples/klipper/run.sh   # M3 and M7
# Open build/klipper/{m3,m7}/{host,full,both-edge}/flamegraph.html
# Summary: build/klipper/compare.md
```

Klipper normally runs planning and step generation on its Linux host, **not**
on the MCU. Only the C helpers are cycle-counted on Arm; Python planning is
untimed fixture preparation. Builds retain Klipper's `-O2`, LTO, and software
floating point even on M7. See the example README for compiler flags, audits,
board shims, and the limits of the timing model.

## Validate estimates on the L152

The servo and drDRO fixtures are also PlatformIO projects. The on-device runner uploads
it through ST-LINK and reads DWT cycle samples and audit results from RAM; no new
wire protocol is needed. See [the runner instructions](harness/device/README.md).
M3 is hardware-tested at **32 MHz from HSI/PLL**. The connected F446 runs at
**100 MHz from HSI/PLL**, compared with the F411-style M4F model; it is not F411
hardware validation. Historical H750 measurements are also retained below; they are not H723 validation.

Per-project records show actual, estimated, and estimated upper cycles:
[`servo-isr/TIMINGS.md`](examples/servo-isr/TIMINGS.md) and
[`drdro-isr/TIMINGS.md`](examples/drdro-isr/TIMINGS.md). Regenerate them by driving
ST-LINK/GDB with `./harness/device/validate.sh l152` or `./harness/device/validate.sh f446`.
This standalone shell/Python command needs no pi harness or model API.

The table below uses matching `-Os` builds. The first comparison was invalid
because PlatformIO stripped the hardware optimization flag; these corrected
measurements supersede it. The runner now records and checks the compiler's optimization flag.

These retained measurements use the earlier model revision recorded in their
manifests, not necessarily the current defaults. In particular, the current M3
model separates SRAM instruction fetches from flash prefetch.

<!-- device-timings:start -->
| Region | Measured mean cycles | Model mean (mean low–high) | Full band width | Mean inside band | Δ from model mean |
|---|---:|---:|---:|---:|---:|
| servo before | 496,562.8 | 500,024.2 (439,746.7–529,115.6) | 17.87% | yes | -0.69% |
| servo after | 75,027.9 | 75,882.4 (65,282.9–81,332.8) | 21.15% | yes | -1.13% |
| drDRO disabled | 405.0 | 305.0 (266.0–408.0) | 46.56% | yes | +32.79% |
| drDRO fractional-sync | 885.2 | 802.9 (667.9–948.6) | 34.95% | yes | +10.25% |
| drDRO index-accelerate-cap | 1,702.0 | 1,654.2 (1,349.0–1,873.6) | 31.71% | yes | +2.89% |
| drDRO negative-jog | 1,473.5 | 1,413.1 (1,157.4–1,617.0) | 32.52% | yes | +4.28% |
| drDRO jog-stop | 1,356.8 | 1,285.9 (1,053.4–1,480.0) | 33.17% | yes | +5.51% |
<!-- device-timings:end -->

Band width is `(mean high − mean low) / model mean`; Δ is
`(measured mean − model mean) / model mean`, both as percentages. These are
**model bands, not statistical confidence bounds**. Being inside a wide band
is not the same as predicting the mean within 1%. The
[measurement record](docs/measurements/l152/) includes observed min/max,
per-input band coverage, raw samples, provenance and comparison formulas.
All fixture audits passed. Code runs from flash except the drDRO ISR in SRAM;
markers are not overhead-subtracted. The model has not been fitted to these data.
[Breakpoint tracing of servo after](docs/measurements/l152/after-diagnosis.md)
finds opposite errors in the copy loop and trajectory appends; their cancellation
makes the aggregate error look smaller than some of the component errors.

Point estimates aim to err slightly high for highly variable instruction costs.
That is not a one-sided guarantee. **We do not model the load/store bus**:
`memcpy` and other copy loops may be underestimated, even by the estimated upper
bound. Arithmetic overestimates can cancel memory underestimates in a total.
See [the shared timing policy](harness/TIMING.md#intent-and-limits-shared-by-all-profiles).

We measure whole marked workloads with their real instruction ordering, not
loops hammering one instruction to benchmark an isolated instruction cost.
Dependencies, branches, fetches and contention contribute as the instructions
are interleaved in these examples. We need not model every pipeline mechanism
to obtain useful, modestly conservative estimates. A 1% accuracy check is a
diagnostic, not a reason to remove a safe overestimate. A pass does not guarantee it
for unmeasured code or different memory/clock configurations.

## Read a flamegraph

Widths show summed modeled point-estimate cycles. Click a frame to zoom,
Reset to return, or search for a function, opcode, or address. Horizontal
position is not time order. Instruction leaves partition a function's self
cost; a function's width includes its descendants.

Hover details show calls and cycles per call, instruction executions and
cycles per execution, or samples at group level. Calls are reconstructed
from instruction flow; symbol-crossing jumps are treated as tail calls.
Counts are per displayed call path. Exception/interrupt unwinding, threads,
and arbitrary nonlocal stack transfers are not supported.

## Benchmark your own code

Build a bare-metal ELF with `harness/start.c` and `harness/link.ld`, or use
`harness/env.sh` from Bash. The fixture defaults to a single Cortex-M3
vCPU and the `mps2-an385` memory layout. Set `QB_CPU=m4f` for Cortex-M4F
hard-float compilation and QEMU's `mps2-an386`; startup enables the FPU.
`QB_CPU=m7` selects Cortex-M7, `fpv5-d16` hard float, and QEMU's `mps2-an500`.
Use the same `QB_CPU` when building and running. For example:

```sh
export QB_CPU=m4f
source harness/env.sh
qb_link /tmp/example-m4f.elf harness/example.c
harness/run_fast.sh /tmp/example-m4f.elf /tmp/example-m4f
```

M4F runs use explicit FPU costs, ART-like instruction/literal caches, and SRAM
fetch penalties. M7 runs use serialized FP costs and 32 KiB instruction/data
cache estimates, without dual-issue modeling. These are rough estimates, not
calibrated models. The M7 profile interprets QEMU SRAM code as a cached AXI-SRAM
proxy, **not** as H723 DTCM despite the fixture's `0x20000000` address.
`QB_CPU=m3` selects Cortex-M3 with software floating point.

```sh
source harness/env.sh
qb_link /tmp/example.elf harness/example.c
harness/run_fast.sh /tmp/example.elf /tmp/example
```

A benchmark defines non-inlined `mark_begin()` and `mark_end()` functions
with compiler memory barriers. Each call pair delimits one measured region.
Before each group, print `NAME COUNT\n` through `semi_puts()`. Group names must
be unique, contain no whitespace, and appear in region order. Prefix audit
or diagnostic lines with `#`. Return nonzero from `main()` on audit failure.
See [`harness/example.c`](harness/example.c).

The fast runner aggregates costs in a QEMU plugin rather than writing one
text line per instruction. To retain a compact PC trace and draw a flamegraph:

```sh
QB_PC_TRACE=/tmp/example.pcs harness/run_fast.sh /tmp/example.elf /tmp/example
python3 harness/count.py /tmp/example.elf - /tmp/example.out --ws 2 \
  --pc-trace /tmp/example.pcs --flamegraph /tmp/example.html > /tmp/replayed.json
cmp /tmp/example.json /tmp/replayed.json
```

Use the **same CPU profile and wait-state setting** for collection and replay.
For example, add `--cpu m4f --ws 3` or `--cpu m7 --ws 3` to `count.py` when
replaying the corresponding profile. `count.py`
needs the toolchain on `PATH` when invoked directly. The text runner,
`harness/run.sh ELF PREFIX`, remains useful for checking the plugin; set
`KEEP_LOG=1` to retain its much larger log.

For M7, retain **both** `PC_TRACE` and `PC_TRACE.divs`. The sidecar records
32-bit `(pc, numerator, divisor)` triples for division instructions, including
outside marked regions. Replay finds it automatically, or accepts
`--division-trace FILE`. Without operands, old PC traces still work but use
fallback division costs and report `division_mode: fallback`; they do not
reproduce operand-aware collection totals. `division_mode: operands` reports
availability, not complete calibration coverage: unmeasured buckets still use
the fallback. Instruction logs expose each bucket and whether it was measured.
A truncated or mismatched sidecar is an error. The M7 text runner also collects operands and checks its text-PC
replay against plugin aggregation. Recollect old `.model`/`.regions` files;
the binary transport version changed with the new M7 model.

## Replay performance

The fast runner aggregates totals inside QEMU rather than writing text traces.
Detailed replay streams compact PCs through predecoded instruction metadata;
flamegraphs share group trees and total their leaves once. See
[how collection and replay stay fast](docs/replay-performance.md) for the
implementation tricks and their tradeoffs.

## What the cycle model does not promise

QEMU does not supply hardware instruction timings. Each model assigns an
instruction cost range and a point estimate, accounting for observed branch
flow, preceding load/store instructions (M3/M4), decoded load-address
hazards and observed divider operands (M7), IT blocks, and modeled flash fetches.
The M3 profile assumes 64-bit flash lines and a two-line prefetch buffer;
the F411 and H723 cache assumptions are linked from the
[cycle-model comparison](docs/cycle_model_comparison.md). These estimates guide
comparisons, not guaranteed upper limits. See
[using estimates for ISR budgets](docs/using_estimates.md) for relative changes,
the goal of slightly high estimates, and hardware checks.

Unknown instruction mnemonics currently receive a generic fallback cost.
F411 and H723 profiles give known FP operations explicit costs, but do not
model dependencies, overlap, or the complete instruction set. Their cache and
memory rules are simplified approximations, not validated hardware models.

`harness/selfcheck.c` provides divide and flash-line probes. The QEMU path is
covered by tests. Its optional hardware DWT path has not been rerun as part
of this extraction. Calibrate against a physical board before using absolute
cycle estimates to make real-time decisions.

## Tests and layout

```sh
python3 -m unittest discover -s tests -v
```

Integration tests skip when optional QEMU/toolchain dependencies are absent.
They compare text tracing, plugin collection, and trace replay across CPU
profiles and wait-state settings. Unit tests cover FP costs, cache conflicts,
line crossings, SRAM fetch penalties, flamegraph calls, and tail-call returns.

- `harness/`: collection, the current target/runtime fixture, timing model,
  reports, and visualization. Collection and timing are still partly coupled
  in `count.py`; extracting this tree is not a completed backend redesign.
- `examples/`: two standalone solver snapshots and shared inputs/audits.
- `tests/`: harness checks independent of the original firmware repository.
- [`ORIGIN.md`](ORIGIN.md): source provenance and retained license notice.

## License

MIT; see [`LICENSE`](LICENSE). QEMU, the compiler, newlib, and other external
build/runtime dependencies retain their own licenses and are not vendored.
