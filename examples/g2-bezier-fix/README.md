# Measure g2's quintic Bezier initialization and stepping

Compare the quintic velocity arithmetic in `g2core/plan_exec.cpp` on Cortex-M3
and Cortex-M7. Initialization computes five forward differences; steady
segments then update velocity and differences with five float additions.
The fixture checks the resulting trajectory against the quintic polynomial.
No g2 firmware changes or PlatformIO build are needed.

```sh
G2_ROOT=~/g2 ./examples/g2-bezier-fix/run.sh       # both targets (default)
./examples/g2-bezier-fix/run.sh m7               # M7 only
./examples/g2-bezier-fix/run.sh m7 /tmp/bezier-m7 # explicit output directory
```

Requirements are the same as `g2-dda`, including `arm-none-eabi-g++` with C++17.
The default source checkout is `~/g2`. Each run extracts live code, records its
hashes, compiles separate objects and rejects unexpected disassembly before
running QEMU. Collection and trace replay must agree exactly.

## Measured regions

- **init:** the entire `_init_forward_diffs(v_0, v_1)` function body, renamed
  `bezier_init` and kept out of line for measurement.
- **step:** the two velocity assignments followed by the four forward-difference
  assignments from `_exec_aline_head` / `_exec_aline_tail`. Extraction requires
  both head/tail spellings to match. These blocks surround the segment runner
  in g2; the fixture combines only their arithmetic in `bezier_step`.

Before the first steady step, an unmeasured `bezier_prime` advances differences,
just as the first segment does after initialization. Intermediate steps advance
both velocities and differences; the final segment advances only velocities
and is audited but unmeasured. This preserves the recurrence's ordering without
including planning, kinematics, step preparation, or the segment runner itself.

The runtime structure contains the consecutive source fields from `segments`
through `forward_diff_5`. Their types and relative offsets are extracted from
`planner.h`; the full planner's prefix and unrelated state are omitted. `mr`
is an external runtime pointer. Both kernels execute from flash, as the
unannotated source function normally does; unlike the DDA ISR, they are not
marked `HOT_FUNC`.

Markers, ABI argument setup and call/return costs are not subtracted. Extraction
forces standalone calls instead of reproducing any inlining into the full
planner, so this measures the kernels, not complete planner latency.

## Keep GCC from benchmarking constants

The compiler should optimize arithmetic, but must not replace a workload with
precomputed answers. The fixture separates the information it can see:

1. `inputs.cpp` builds a deterministic **volatile** input table at runtime.
2. `main.cpp` loads that table outside markers, passes velocities as arguments,
   and stores the segment count in runtime state.
3. Extracted `kernel.cpp` is compiled independently. It cannot see input values,
   their generator, the loop bounds or constant-velocity scenario selection.
4. No LTO is allowed. All kernel entry points are `noinline`; state is ordinary
   memory, not volatile, so legal optimization inside a kernel remains enabled.
5. After every measured call, audits read the results. Every velocity/difference
   also contributes to a volatile checksum.

`check_disassembly.py` checks **object code and linked ELF disassembly** on every
run. It requires real calls to the kernels, an external `mr` relocation, a runtime
segment-denominator load and divide, all seven initialization output stores,
all six step output stores, and exactly five runtime step additions. It rejects
constant-propagated kernel clones. It intentionally fails closed if a compiler
changes the checked instruction patterns; inspect the new code before changing
those checks. This is a guard for this fixture, not a general proof of compiler
behavior.

The first build was also inspected at the call sites: M7 loads input velocities
and segment count from RAM, passes velocities through `s0`/`s1`, and calls the
same initializer for all scenarios. The kernel converts those argument registers
to double, loads `segments` through `mr`, performs `vdiv.f32`, and writes runtime
results. No endpoint or segment-count specialization appears.

Artifacts include `kernel-disassembly.txt`, `disassembly.txt`, `symbols.txt`,
`disassembly-check.txt`, `compiler.txt`, and the separate object files.

### Floating-point flags matter here

The runner follows g2/Motate's defaults: `-Os`, `-std=gnu++17`, no RTTI or
exceptions, strict volatile bitfields, separate function/data sections, and
**no LTO, no fast-math, no single-precision-constant rewrite**. M3 uses soft
float. M7 uses `-mfpu=fpv5-d16 -mfloat-abi=hard`, matching Motate's SAMS70
configuration. Compiler: GCC Arm 16.2.0 for the recorded run.

The source's unsuffixed literals (`6.0`, `15.0`, etc.) are preserved. Although
runtime fields are float, initialization performs double arithmetic and narrows
results back to float. The M3 disassembly retains `__aeabi_f2d`, `__aeabi_dmul`,
`__aeabi_dadd` / `dsub`, `__aeabi_d2f`, plus single-precision helpers. M7 retains
f32/f64 conversions, `vmul.f64` and eight `vfma.f64` instructions under GCC's
default FP-contraction policy. These are legitimate optimizations of runtime
operands, not constant folding of benchmark inputs. No flags disable contraction
or force float literals.

The M3 constant-velocity case is cheaper because software FP helpers take shorter
paths for zero differences, **not** because GCC compiled a specialized kernel.
M7 executes the same FP kernel in every scenario; cache warmup changes the first
group's mean.

## Inputs and correctness

Four scenarios each use 16 inputs: acceleration, deceleration, constant velocity,
and a small velocity change (`+0.001f` at varied baselines). Segment counts are
2, 3, 4, 8, 16, 32, 64, and 128, each twice per scenario.

Each target measures **64 initializations and 1,928 intermediate steps**. Audits
check both velocity outputs against the independent double-precision polynomial

```
v(t) = v0 + (v1 - v0) * t^3 * (10 - 15*t + 6*t^2)
```

at the proper segment endpoints. All five differences must remain finite.
Final endpoints are checked too: 2,056 audited states in total. The tolerance is
200 ppm of `max(1, |v0|, |v1|)`; the observed maximum was **less than 4 ppm** on
both targets. This is an audit of these inputs, not a precision guarantee for
longer sections or all velocities. Audit/reference work is outside markers but
can affect modeled cache state between calls.

## Results and elapsed time

The initial full M3+M7 run took **19.15 s wall time**, including compilation,
disassembly checks, QEMU collection, exact replay, flamegraphs and reports.

| Target | Total | QEMU collection | Replay + flamegraph |
|---|---:|---:|---:|
| M3 | 15.82 s | 1.77 s | 13.22 s |
| M7 | 3.31 s | 0.85 s | 1.63 s |

Every run records these times in `build/g2-bezier/{m3,m7}/timings.json`.

Mean **modeled cycles**, not measured CPU cycles:

| Region | M3 | M7 |
|---|---:|---:|
| init-accelerate | 2,900.8 | 202.5 |
| step-accelerate | 362.9 | 56.0 |
| init-decelerate | 2,893.2 | 197.0 |
| step-decelerate | 363.6 | 56.0 |
| init-constant | 2,134.8 | 197.0 |
| step-constant | 241.0 | 56.0 |
| init-small-delta | 2,931.8 | 197.0 |
| step-small-delta | 350.5 | 56.0 |

Flamegraphs:

- `build/g2-bezier/m3/flamegraph.html`
- `build/g2-bezier/m7/flamegraph.html`

Each directory also contains `report.md`, `benchmark.json`, `benchmark.out`, a
PC trace, source manifest, generated code and the ELF/link map. Reports use
100 MHz only to convert cycles to illustrative milliseconds; compare cycles
rather than inferring real g2 clock speeds from those times.

M3 defaults to one modeled flash wait state, M7 to three (`QB_WS` overrides).
The M7 profile is the harness's approximate H723 cache/FP model, not SAMS70
hardware timing. It does not model dual issue, the complete FP dependency
pipeline, real memory buses, contention or interrupt latency. These results
show the software-FP versus hardware-FP work under the harness model; they are
not a calibrated M3/M7 speedup measurement or a WCET bound.
