# Compare three Bezier initialization formulas without changing g2

Measure the original quintic initialization, a shared double velocity difference,
and a float-only formulation on M3 and M7. The fixture lives in a new directory
and writes a new build tree. It does not edit g2, the harness, the original
`g2-bezier` fixture, or their existing results.

```sh
G2_ROOT=~/g2 ./examples/g2-bezier-variants/run.sh
# Or one target:
./examples/g2-bezier-variants/run.sh m7
# Or one build:
./examples/g2-bezier-variants/run-one.sh m3 shared-float
```

The main runner accepts `[all|m3|m7] [OUTPUT_DIRECTORY]`. The one-build runner
accepts `CPU VARIANT [OUTPUT_DIRECTORY]`. Defaults write only beneath
`build/g2-bezier-variants/`.

## What changes

- [`original/`](original/): source arithmetic unchanged.
- [`shared-double/`](shared-double/): compute `double(v1) - double(v0)` once,
  then multiply by 6, -15, and 10. Keep the remaining double literals.
- [`shared-float/`](shared-float/): compute a float difference, multiply by
  float constants, and use float constants for the remaining initialization.

`extract.py` reads the live g2 source and records its hashes. Each output has
`kernel.cpp` and `variant.patch`, so the exact transformation can be inspected.
`common/` is a local copy of the earlier input/audit fixture, extended here;
it does not import or modify that in-progress fixture. Stepping arithmetic is
identical in all three variants.

Compile flags remain `-Os`, C++17, no RTTI/exceptions, strict volatile bitfields,
no LTO and no fast-math. M3 uses software float; M7 uses `fpv5-d16` hard float.
The recorded compiler is GCC Arm 16.2.0. Default model wait states are M3=1 and
M7=3; `QB_WS` overrides them. Kernels run from flash, not `HOT_FUNC` SRAM.

## Check what GCC actually executes

Inputs are read from a volatile runtime table. Inputs, caller/audit, and kernel
are compiled as separate objects with no LTO; standalone kernels are noinline.
Results are audited and feed a volatile checksum. `check_disassembly.py` requires
runtime state loads, the segment-count divide, all output stores, all five step
additions, real linked calls, and no constant-propagated kernel clones. It checks
FP width by variant; unexpected code generation stops the runner for inspection.

The disassembly confirms that the original does **not** silently become float-only:

```asm
; Original M7: A = -6.0*v0 + 6.0*v1
vcvt.f64.f32 d6, s1       ; float v1 -> double
vmov.f64    d3, #24      ; double 6.0 (encoded FP immediate)
vcvt.f64.f32 d4, s0       ; float v0 -> double
vmov.f64    d5, #152     ; double -6.0
vmul.f64    d7, d6, d3
vfma.f64    d7, d4, d5
vcvt.f32.f64 s10, d7     ; only now narrow to float A
```

The original M3 object contains five `__aeabi_f2d`, thirteen `__aeabi_dmul`,
seven `__aeabi_dadd`, one `__aeabi_dsub`, and six `__aeabi_d2f` call sites in
initialization. The +/-6 literal-pool high words are `0x40180000` and
`0xc0180000`, paired with zero low words: IEEE double +/-6, not float constants.

Sharing double `dv` reduces the M3 initializer to ten double-multiply and five
double-add call sites. The float-only initializer has **no double helpers**;
its M7 counterpart has **no f64 instructions**. Its float FMAs remain enabled
under GCC's default contraction policy.

This does not mean every unsuffixed literal forces a double instruction. GCC
already folds some individual expressions to float operations when it can
preserve the result; the original `120.0 * Ah_5` is one example. The conversions
and double arithmetic above are the remaining cost that the new variants target.

## Precision checks without enormous traces

The measured inputs match the earlier sample: acceleration, deceleration,
constant velocity and small delta, with 16 inputs per scenario and 2..128
segments. Each build measures 64 initializations and 1,928 intermediate steps.
The short audit checks 2,056 states against an independent double polynomial.
Its bound is 200 ppm of `max(1, abs(v0), abs(v1))`.

A separate **untraced QEMU executable** links the exact same `kernel.o` and
checks 24 longer trajectories: each endpoint pair below at 128, 1024 and 4096
segments. These are not host-float substitutes for the target audit.

| Case | v0 | v1 |
|---|---:|---:|
| 0 | 0 | 0.000001 |
| 1 | 0.000001 | 0 |
| 2 | 1 | 1,000,000 |
| 3 | 1,000,000 | 1 |
| 4 | 1,000,000 | 1,000,000.125 |
| 5 | 1,000,000.125 | 1,000,000 |
| 6 | 0.000001 | 0.000002 |
| 7 | 100 | 100.001 |

The stress executable checks **41,984 states per build**. It reports every
trajectory's maximum error, nonfinite results and count over the 200 ppm bound
in `stress.out`. The summary refuses missing/incomplete or nonfinite stress
results; tolerance exceedances are shown rather than silently called a pass.
The `max(1, ...)` scale is an absolute-error floor for tiny velocities, not a
relative-to-delta accuracy guarantee. All velocity/difference fields must stay
finite; velocity endpoints are compared to the polynomial. Difference fields
are not individually checked for bitwise identity with the original.

The first attempt included stress work in the traced executable. Its M3 trace
grew to 570 MB and the overall command hit a **240 s timeout during replay**.
No comparison was reported from that incomplete run. Separating the unmeasured
stress executable reduced its run time to about 0.5 s on M3 and 0.12 s on M7,
without altering the measured workload. The successful run replaced the
incomplete artifacts only in this new build tree.

## Recorded results

Mean **modeled cycles** across the four scenarios:

| CPU | Initialization | Original | Shared double | Shared float |
|---|---|---:|---:|---:|
| M3 | cycles | 2,715.1 | 2,201.2 | 1,392.9 |
| M3 | speedup | 1.00x | 1.23x | 1.95x |
| M7 | cycles | 198.1 | 186.2 | 153.0 |
| M7 | speedup | 1.00x | 1.06x | 1.29x |

All short audits, finite-value stress checks and exact trace replays passed.
No stress state exceeded 200 ppm. Precision diagnostics, rounded **upward**
to 0.001 ppm:

| Variant | Short-sample maximum | Long stress maximum |
|---|---:|---:|
| Original | 3.398 ppm | 141.181 ppm |
| Shared double | 3.398 ppm | 141.181 ppm |
| Shared float | 2.019 ppm | 142.560 ppm |

Both CPUs reported these same error ceilings. Matching reported maxima does
not establish bitwise equivalence. The worst stress trajectory was the 4096
segment deceleration from 1,000,000 to 1. Float-only improves the short sample's
maximum but slightly worsens the long stress maximum; it is not uniformly more
accurate. More extreme ranges and longer sections remain untested.

Stepping did not improve: M7 stayed at 56 modeled cycles. M3 means were 329.5,
329.5 and 330.5 cycles respectively. The kernel source is unchanged; link layout
and data-dependent software-FP paths can affect these figures. Do not interpret
the initialization speedup as a speedup of the whole trajectory or planner.

The successful six-build comparison took **59.65 s wall time**, including
compilation, checks, collection, replay, flamegraphs, untraced stress and reports.
This excludes the earlier failed 240 s attempt. Per-build totals:

| Target | Original | Shared double | Shared float |
|---|---:|---:|---:|
| M3 | 16.63 s | 16.10 s | 15.98 s |
| M7 | 3.61 s | 3.58 s | 3.53 s |

## Outputs and limitations

- Comparison: `build/g2-bezier-variants/comparison.md` and `comparison.json`.
- Total wall time: `build/g2-bezier-variants/timings-all.json`.
- Each `build/g2-bezier-variants/<m3|m7>/<variant>/` contains:
  - `flamegraph.html`, `report.md`, `benchmark.json`, `benchmark.out`, PC trace;
  - `stress.elf`, `stress.out`, and separate phase times in `timings.json`;
  - ELF, objects, disassembly, checks, flags, source hashes and variant patch.

The fixture measures extracted arithmetic with call/marker overhead, not the
complete planner or any interrupt entry. The runtime contains only the relevant
consecutive source fields; the full planner prefix is omitted. M7 uses the
harness's approximate H723 cache/FP model, not SAMS70 hardware timing. Models
omit real memory buses, contention and M7 dual issue. Cache state persists across
measured calls and includes audit/setup effects. A small warmup/layout difference
from the older fixture is expected; compare these three new builds to each other.

The shared-double version is the conservative first candidate. Float-only buys
more modeled speed, especially on M3, but the broader precision audit is still
bounded evidence, not a guarantee for every g2 move. Nothing has been applied
to production firmware.
