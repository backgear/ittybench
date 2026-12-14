# Measure Marlin planning and step generation on M3 and M7

Run Marlin's lookahead, acceleration-profile calculation, and stepper arithmetic
without a board. The fixture extracts complete functions from a live checkout,
compiles them separately from runtime inputs, and counts their execution under
QEMU. It does not build the whole firmware or edit the Marlin checkout.

```sh
cd ~/ittybench-cyccnt
MARLIN_ROOT=~/marlin ./examples/marlin/run.sh
# Or: ./examples/marlin/run.sh m3 /tmp/marlin-m3
python3 workloads/test_motion_paths.py
```

The default output is `build/marlin/`. Each of
`{m3,m7}/{trapezoid,s-curve}/` contains `report.md`, `flamegraph.html`, benchmark
JSON, semihosting output, exact replay JSON, elapsed times, ELF, map, symbols,
object and linked disassembly, preprocessed kernel source, and source hashes.
`comparison.md`, `comparison.json`, and `timings-all.json` summarize all four
builds. Large PC traces are removed only after replay matches the collected JSON.

## What runs

`extract.py` retains the source functions' arithmetic and preprocessor branches:

- `Planner::recalculate`, reverse pass, reverse/forward kernels, and trapezoid
  recalculation; the ring wraps across its end during the tests.
- `Planner::calculate_trapezoid_for_block`, including the triangular case where
  the requested cruise speed cannot be reached. Both conventional acceleration
  and `S_CURVE_ACCELERATION` are built.
- `Stepper::pulse_phase_isr`, including four-axis Bresenham error updates,
  position accounting, and step-event completion.
- `Stepper::block_phase_isr`, including block fetch/release, direction changes,
  initial setup, acceleration, cruise, and deceleration scheduling.
- ARM fixed-point Bézier coefficient calculation/evaluation, and the 32-bit
  timer-division path. The standalone Bézier test runs in both builds; only the
  S-curve ISR uses it for scheduling.

`block_t`, its volatile bit flags, the planner's arithmetic helpers, and release
helpers also come from Marlin. `core/macros.h` and the shared 32-bit multiply
helper are copied unchanged. The small compatibility header supplies class
state, four-axis vector/bit interfaces, and hardware stubs. It preserves volatile
queue indices, one-byte directions, and the selected configuration's constant
single-step ISR and single extruder indices.

The microbenchmarks cover long cruising moves, short triangular moves, XYZ+E
moves, low step rates, and a 12-block window from the shared serpentine. The
summary uses equal-weight scenario means; it is not weighted by distance or
motion time.

## Use the same serpentine as g2

[`workloads/motion_paths.h`](../../workloads/motion_paths.h) supplies the geometry
for both this fixture and `g2-planner`: six 6 mm straights, each followed by an
approximately 0.6 mm-chord half-circle of diameter 3 mm, then a 3 mm run into the
stop. There are 55 moves, ending at `(3, -18)` mm.

The Marlin adapter quantizes absolute endpoints at 80 axis steps/mm and uses
F800, 1000 mm/s² acceleration, and prepared 10 mm/s junction ceilings. For slanted
chords, event steps/mm is the dominant-axis count divided by Euclidean length,
not a fixed 80 event steps/mm. There is no extrusion on this path.

Three groups exercise the complete path:

- `stream-plan-serpentine`: append all 55 prepared blocks, running native
  recalculation after each append. Retire an old block when the 16-slot ring fills.
  This group includes copies, enqueue/recalculate, and mock retirement, but does
  not step the retired blocks.
- `pulse-serpentine`: execute every step of all 55 blocks, measuring the pulse
  phase. Scheduling and queue refill run outside measured regions.
- `schedule-serpentine`: execute the same path again, measuring the block phase.
  Pulses and queue refill run outside measured regions. The next block is fetched
  by Marlin itself; refill/recalculation can run while that block is busy.

The step tests check every block endpoint and the final integer position
`(240, -1440, 0, 0)`. The shared geometry test compares all coordinates bit-for-bit
with the original g2 generator on the host. Sharing geometry does **not** make
these planner costs directly comparable to g2's: g2's example also measures line
insertion, junction limits, and firmware-specific jerk-limited segmentation.

## Native STM32 compile settings

Both targets follow Marlin's unified `STM32` HAL, not the older Maple HAL.
`ini/stm32-common.ini` selects Arduino_Core_STM32 2.6.0 and GCC 12.3.1. The runner
prefers that installed PlatformIO toolchain when present; `QB_TOOLCHAIN` and
`QB_CXX` can override it. Exact compiler versions and flags are saved per build.

- `-Os`, C++17, `-fsingle-precision-constant`, `-DNDEBUG`,
  `-D__MARLIN_FIRMWARE__`.
- No RTTI, exceptions, thread-safe statics, sized deallocation, or C++ atexit;
  function/data sections; `max-inline-insns-single=500`.
- M3: `-mcpu=cortex-m3 -mthumb -mfloat-abi=soft`.
- M7: `-mcpu=cortex-m7 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard`.
  This deliberately matches the **pinned 2.6.0 core's build script**, which chooses
  the older single-precision FPU instruction subset even for M7. Newer installed
  STM32 cores may select `fpv5-sp-d16`; the harness default `fpv5-d16` is not used.
  See [the pinned core script](https://github.com/stm32duino/Arduino_Core_STM32/blob/2.6.0/tools/platformio/platformio-build.py).
- The shared HAL's timer is 2 MHz. Its count type is `uint32_t`, but its maximum
  interval is `UINT16_MAX`, giving a minimal step rate of 30 steps/s.

The firmware's Arduino/CMSIS peripheral defines and startup/linker files are
replaced by the QEMU harness. Newlib supplies the math functions. There is no LTO
or fast-math. Selected measured entry points are marked `noinline,noclone`;
Marlin's forced-inline Bézier functions remain inline inside the block phase and
standalone wrappers. These boundaries make the microbenchmarks repeatable but
can add call costs compared with a complete optimized firmware build.

## Checks and limits

The target audits finite and bounded lookahead speeds, acceleration/deceleration
reachability, profile boundaries, minimum rates, exact Bresenham endpoints and
residuals, block completion, queue draining, timer division, and Bézier
monotonicity/error against a double-precision polynomial (within two steps/s).
`disassembly-check.txt` verifies linked runtime calls, no constant-propagated
kernel clones, live loads/stores, ARM `UMULL`/`SMLAL`, integer division, software
float on M3, and hardware single precision on M7. Inputs are volatile, in a
separate translation unit, and results are consumed.

This is an isolated arithmetic fixture, not a full Marlin timing result:

- Input blocks are prepared by the adapter. `_populate_block`, junction-deviation
  calculations, G-code, kinematics, and mm-to-step conversion are not measured as
  Marlin firmware operations.
- Configuration: Cartesian XYZ, one extruder, one step per ISR, no adaptive step
  smoothing, linear advance, input shaping, or other optional motion features.
- GPIO writes, pulse-width waits, endstop reads, and hardware direction delays are
  stubbed. The top-level interrupt scheduler and timer-register programming are
  not measured.
- No real interrupt races, flash/cache behavior, DMA, or peripheral contention
  are reproduced. QEMU machines are not STM32F103 or STM32H743 boards.
- Reports use the harness's approximate M3/M7 cost models (one/three flash wait
  states). Conversion to microseconds assumes 72/480 MHz; it is not a measured
  board clock or calibrated latency. See `docs/cycle_model_comparison.md`.
