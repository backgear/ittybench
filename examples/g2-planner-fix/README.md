# Count g2's whole motion planner on M3 and M7

How much CPU does g2core's planner spend to move a tool along a path, and what does that cost on a
Cortex-M3 with software floating point (the Due-class boards) against a Cortex-M7 with an FPU (the
SAMS70 boards)? This example runs the real planner, compiled from a live checkout, over two paths
and counts every instruction from the first queued move to the last executed segment.

The square and rounded-serpentine geometry now comes from
[`workloads/motion_paths.h`](../../workloads/motion_paths.h), also used by the Marlin
fixture. Queue service and drain behavior remain local to this adapter. The host
geometry test checks every coordinate bit-for-bit against the original generator.
Existing results below predate this source-only refactor; they have not been rerun.

```sh
G2_ROOT=~/g2 ./examples/g2-planner/run.sh        # M3 and M7, HEAD and HEAD + guard, then compare.md
./examples/g2-planner/run.sh m7                  # M7 only
python3 examples/g2-planner/compare.py           # reprint the comparison
```

Requirements are the root README's, plus `arm-none-eabi-g++` with C++17 and `patch`. A full run
takes about ten minutes, nearly all of it trace replay for the flamegraphs. Outputs, per core and
build, are in `build/g2-planner/{m3,m7}/{head,guard}/`: `flamegraph.html`, `report.md`,
`benchmark.json`, `benchmark.out`, `source-manifest.json`, disassembly, symbols, map, and ELF. The PC
trace is deleted after replay agrees with collection.

## What is measured

Each core gets two ELFs. One is built from the checkout as it is (`head`). The other adds
`guard.patch` (`guard`), a one-condition change to `plan_zoid.cpp` that keeps a misleading
deceleration hint from shortening a block's plan (see below). Each ELF runs four groups, one region
each:

| group | path | `jt` | junction cache |
|---|---|---|---|
| `square-edge` | 20 mm square, four corners | settings file (0.1) | jerk included, as HEAD computes it |
| `square-fixed` | same | same | jerk left out (the junction fix) |
| `serpentine-edge` | six 6 mm straights joined by 3 mm half-circles of 0.6 mm chords, then 3 mm into the stop | 2.5 | jerk included |
| `serpentine-fixed` | same | 2.5 | jerk left out |

A region spans everything the planner does for the path, interleaved the way a streaming host would
drive it: `mp_aline()` (queueing and back-planning), `mp_planner_callback()`, `mp_forward_plan()`
(including `mp_calculate_ramps()`), and `mp_exec_move()`, which produces each segment. The machine
is the Othermill: `extract.py` resolves `settings_othermill.h` from the checkout as the preprocessor
would (xjm 500, jt 0.1, 4.8768 mm/rev, 8 µstep, 1500 mm/min axis limit) and writes `profile.h`. The
job feed is F800.

Five planner files are compiled unmodified from `$G2_ROOT/g2core`: `planner.cpp`, `plan_line.cpp`,
`plan_zoid.cpp`, `plan_exec.cpp`, and `util.cpp`. They are built as g2 builds them: `-Os`, gnu++17,
no RTTI or exceptions, no LTO. `main.cpp` and `include/` replace the rest of the firmware. Above
the planner, they set the axis limits and junction cache and queue moves. Below it, they stand in
for the stepper layer: `st_prep_line()` adds each segment's time and steps to running totals, and
the fake encoders hand those totals back.

### Audits

After each region the fixture checks:

- Planned time (the sum of segment durations) must match, within 2 ms, the value the QEMU demo and
  the host simulator report for the same settings: square 6352 / 6729 ms (edge / fixed); serpentine
  5348 ms, or 5214 ms with the guard.
- The commanded steps must bring the tool back to the end of the path.

A mismatch fails the run.

## What this does not measure

- **The real stepper layer.** g2's `st_prep_line()` computes DDA parameters for every motor; the
  stand-in only adds. The DDA interrupt itself is measured by the `g2-dda` example.
- **Interrupt structure.** In firmware, `mp_exec_move()` runs from a software interrupt at segment
  rate while planning runs at a lower priority. Here one loop calls both, so a region reports their
  sum, not the worst case of either. The flamegraph separates them by function.
- **Cycles.** These are ittybench's model estimates (M3 with one flash wait state; M7 as the H723
  profile), not measured time. See `docs/cycle_model_comparison.md`.

## The two bugs these groups exercise

**Bug 1, the junction cache** (`5b11fb9c`, 2019). A merge left jerk in `max_junction_accel` *and*
in the corner formula that uses it, so corner speed scales with xjm². "edge" is HEAD as shipped;
"fixed" takes jerk out of the cache. Cornering faster means fewer, shorter segments on the square,
and the counts follow.

**Bug 2, the deceleration hint** (`6b99643e`, 2020). Back-planning can mark a block
`PERFECT_DECELERATION`, claiming it will enter at its braking velocity. Forward planning then
plans the whole block as one ramp down from its actual entry. If that entry is lower than the hint
claimed, the block glides when it could cruise first. `guard.patch` takes the shortcut only when the
entry matches the hint. On the serpentine the glide is the final 3 mm straight. The guarded build
reaches the stop 134 ms sooner, in fewer segments.

## Results

From the first run (GCC Arm as in `compiler.txt`, M3 at one wait state, M7 as the H723 profile).
`compare.md` has the full table.

| group | build | segments | M3 kcycles | M7 kcycles | M3/M7 | M3 cycles/segment | M7 cycles/segment |
|---|---|---:|---:|---:|---:|---:|---:|
| square-edge | head | 3,180 | 14,311 | 3,230 | 4.43× | 4,500 | 1,016 |
| square-fixed | head | 3,372 | 15,219 | 3,423 | 4.45× | 4,513 | 1,015 |
| serpentine-edge | head | 2,678 | 14,077 | 3,156 | 4.46× | 5,257 | 1,179 |
| serpentine-edge | guard | 2,612 | 13,739 | 3,086 | 4.45× | 5,260 | 1,182 |

- **The M3 spends about 4.5× the modeled cycles of the M7.** Almost half of its instructions are in
  `__aeabi_fadd`, and a further 12% in `__mulsf3`: single-precision arithmetic done in software.
  On the M7 the same work is a handful of FPU instructions. Its top costs are the planner's own
  functions, `_exec_aline_segment()` (26%) and `mp_set_target_steps()` (19%).
- **The cost tracks segments, not path shape.** Corners and arcs change cycles per segment by under
  20%. A segment here lasts about 2 ms, so the M3 needs roughly 5,300 cycles every 2 ms: about 3% of
  an 84 MHz core, before the real stepper layer.
- **Neither fix changes the cost per segment.** The junction fix plans the square in 6% more
  segments because it corners more slowly, as it should. The guard plans the serpentine in 66
  fewer segments (134 ms less motion) and executes 2% fewer cycles to do it.
