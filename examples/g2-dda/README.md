# Compare g2's unrolled DDA with its commented loop

Run the DDA timer ISR from `g2core/stepper.cpp` on QEMU's M3 and M7 targets.
The comment near line 317 says unrolling is faster on M3, perhaps not M7.
This fixture measures both spellings and checks each against a reference tick.
It does not build or modify g2 firmware. No PlatformIO is needed.

```sh
# Defaults to ~/g2; override to select another live checkout.
G2_ROOT=~/g2 ./examples/g2-dda/run.sh        # M3 and M7
./examples/g2-dda/run.sh m7                # M7 only
./examples/g2-dda/run.sh m7 /tmp/g2-dda-m7  # explicit output directory
```

Requires the tools listed in the root README, plus `arm-none-eabi-g++` with
C++17 support. The initial run used GCC Arm 16.2.0. Each target writes:

- `build/g2-dda/{m3,m7}/flamegraph.html`
- `report.md`, `benchmark.json`, `benchmark.out`, and `benchmark.pcs`
- `timings.json`: wall seconds for the whole target run, QEMU collection, and
  trace replay/flamegraph generation. Total also includes compilation/reporting.
- `compiler.txt`, `source-manifest.json`, generated C++/runtime declarations,
  disassembly, symbols, ELF, and link map.

Collection and replay must agree byte-for-byte. An audit failure stops the run.

## What is preserved

`extract.py` reads the live source, extracts the complete ISR body, and builds
its second spelling by replacing only the motor-update block with the loop
from the source comment. Both versions retain timer acknowledgment, step-end
writes, the idle return, encoder updates, the downcounter and loader call.
The runtime/encoder structures, encoder macro and 64-bit `DDA_SUBSTEPS`
constant are extracted too. Missing source anchors fail the build rather than
silently selecting another function. The manifest hashes the source inputs.

Compile flags follow the checkout's defaults:

- `g2core/Makefile`: `-Os`, **not** `-O3`.
- Motate `arch/arm.mk`: `-std=gnu++17 -fno-rtti -fno-exceptions
  -fstrict-volatile-bitfields -fdiagnostics-show-option`, Thumb, separate
  function/data sections.
- No LTO, matching the default without `USE_LTO=1`; no fast-math flags.
- M3 uses software floating point; M7 uses `fpv5-d16` hard float, as in Motate's
  SAMS70 configuration. This ISR's arithmetic is integer arithmetic.
- `HOT_FUNC` runs from SRAM, as in Motate's flash linker scripts. The fixture
  copies it with initialized data at startup; check `symbols.txt` for addresses.

The M7 cost model uses H723 cached AXI-SRAM assumptions, **not** SAMS70 TCM or
its memory system. Matching CPU/compiler flags does not make this a SAMS70
hardware timing measurement.

## Inputs and audit

Each variant runs 64 inputs in each of six groups: idle, no steps, all motors
stepping, mixed steps (including an exact zero accumulator), accelerating /
decelerating increments, and final segment tick. Six motors use both encoder
signs and varied starting encoder counts. All 768 calls per target check the
complete runtime and encoder state, GPIO write slots, and loader invocation.
Setup, reference arithmetic and audits are outside the marked regions. Samples
are independently initialized ticks, not a continuous planned motion stream.

## What is mocked, and why it matters

Six distinct step/dir motor types write volatile SRAM slots in place of GPIO
set/clear registers. Direct `motor_N.stepStart()` calls can inline; the loop
uses the external `Motor *Motors[]` array and virtual dispatch. This preserves
an important cost difference in the source comment without assuming that a
pointer-array call costs the same as a direct concrete motor call. Separate
translation units and no LTO keep the pointer-array targets opaque to the ISR.
The minimal startup does not run C++ global constructors; `main()` explicitly
initializes the mock vptrs before measuring.

These are not the actual board driver classes or GPIO addresses. Polarity
branches, null pins, servo/laser/Trinamic behavior, real vtable layouts, timer
register handling and the actual `_load_move()` work are not reproduced.
The loader only counts calls; timer acknowledgment only reads a volatile slot.
No interrupt exception entry/exit is measured: the harness calls the ISR body
as a function. Markers and call/return overhead are not subtracted.

Use these results to inspect loop arithmetic, code size and dispatch costs,
not to claim firmware ISR latency or establish a real-time bound. M7 dual
issue, real bus/peripheral costs and interrupts are not simulated. Cache state
persists across groups, so the idle means include first-call effects.

## Initial result

Both targets passed all audits and exact trace replay. The first combined run
(build + collection + replay + reports) took **25.57 s wall time** on this host.
With the compiler and mock drivers above, unrolling reduced modeled cycles on
both cores, rather than reversing the M3 result on M7:

| Case | M3 unrolled | M3 loop | M7 unrolled | M7 loop |
|---|---:|---:|---:|---:|
| No steps | 223.0 | 298.0 | 214.5 | 292.2 |
| All steps | 300.0 | 466.0 | 296.0 | 461.2 |
| Mixed | 260.3 | 378.9 | 253.1 | 372.9 |

Values are mean **modeled cycles**, not observed CPU cycles. See the generated
reports for all groups, model bands and compiler provenance. Reruns record their
own elapsed times in `timings.json`.
