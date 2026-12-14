# Locate the servo-after timing error

The large initial discrepancy came from a build mistake, not a new expensive
opcode. PlatformIO's `build_unflags = -Os -O2 -O3` removed the `-Os` supplied by
our own `build_flags`. Hardware ran unoptimized code; QEMU ran optimized code.
That comparison was invalid. The corrected configuration keeps `-Os`, records
GCC switches in the ELF, and makes the runner reject a missing recorded `-Os`.

With both builds using GCC 12.3.1 and `-Os`:

| Workload | Hardware mean | Model mean | Model error relative to hardware |
|---|---:|---:|---:|
| servo before | 496,562.8 | 500,024.2 | +0.70% |
| servo after | 75,027.9 | 75,882.4 | +1.14% |

All 256 samples of each workload fall within their corresponding model bands.
The README's initial unoptimized measurements have been replaced, not fitted.
No model costs have been changed.

## New instructions do not explain the initial miss

Dynamic counts cover only the marked regions, with totals checked against the
trace reports. Before executes 369,473 instructions per input on average;
after executes 52,319. After introduces about 31 `UDIV` instructions per input,
mostly in `IntSqrtNorm` and the root helpers. Even raising their modeled cost
from 6 to 12 cycles adds only 186 cycles. Other new instructions (`MLS`, `MUL`,
`MULS`, `MOVW`, `ADDW`, `UXTH`, `BLS`) occur infrequently.

After also has a larger fraction of memory and call instructions because it
removed so much arithmetic. `STRD` counts hardly change: about 200 before and
197 after, despite seven times fewer total instructions.

## Function-entry tracing works

Two reads of DWT CYCCNT separated by a one-second debug halt were identical
(`0x003f7217`). Running for about 100 ms advanced it to `0x007171ad`.

For input zero, hardware and QEMU event names matched exactly in five separate
breakpoint placements. Each run used two hardware breakpoints for the markers
and up to four for selected entries or instruction offsets. Address breakpoints
stop before the prologue; source-line breakpoints might skip it.

Uninterrupted input zero takes **76,882 cycles**, against **77,458 modeled**.
Breakpoint runs, measured from entry to `mark_begin` to entry to `mark_end`,
take 76,834–76,877 cycles. These boundaries differ slightly from the DWT runner's
boundaries. Thus neither the small total differences nor individual intervals
should be treated as exact breakpoint-overhead corrections. Halts can disturb
fetch/pipeline state even though the counter stops. Breakpoint traces locate
errors; uninterrupted runs decide whether we meet 1%.

The raw event pairs are `after-trace-*-{hardware,model}.json`. Model timestamps
sum the existing point-estimate costs, including fetch stalls, up to each event.
Their final timestamps equal the original per-input model series exactly.
The traces were taken with the optimized build before adding the nonallocated
GCC-switch recording section.

## Two errors cancel

The `returns` trace stops at function entries and their return instructions.
Return-instruction execution itself is not included in these intervals.

| Interval, input zero | Hardware cycles | Model cycles | Hardware − model |
|---|---:|---:|---:|
| First CopyPlan | 891 | 766 | +125 |
| First substantial Append | 3,526 | 3,654 | −128 |
| Next substantial Append | 3,290 | 3,416 | −126 |
| Next substantial Append | 3,491 | 3,626 | −135 |
| Next substantial Append | 2,469 | 2,618 | −149 |
| Next substantial Append | 3,430 | 3,574 | −144 |
| Last substantial Append | 9,723 | 9,920 | −197 |
| Last CopyPlan | 891 | 766 | +125 |

The two short Append calls take 80 cycles against 87 modeled. The root-entry
trace does not show one large new root-helper penalty. Error accumulates mostly
through the later Append calls, partly canceled by the final CopyPlan.

The `copyloop` trace narrows the CopyPlan miss further. It samples the actual
four-word copy loop, not a synthetic instruction benchmark:

| Interval | Hardware | Model | Observations |
|---|---:|---:|---:|
| Loop body: first load to comparison | 16 | 14 | 82 iterations |
| Same body, first iteration of each copy | 16 | 13 | 2 iterations |
| Comparison and taken backedge to next load | 5 | 4 | 82 backedges |

The steady loop costs about **three more cycles per iteration** than modeled.
With 42 iterations per copy this explains essentially the whole +125-cycle
CopyPlan discrepancy. The exact split between body and backedge may depend on
debug-resume fetch state; the independent entry/return trace confirms the total.
This points at load/store and loop-fetch/refill modeling, not a new opcode.

The `arithmetic` trace brackets the first multiply and first divide calls inside
Append at their call sites. The sampled multiply intervals are 1–7 cycles above
the model; divides are 3–17 above. Those intervals do not explain why the whole
Append is shorter than modeled. We still need to find its overcounted intervals;
changing all division or multiplication costs would not be justified by these
measurements.

## Next check

The [two-call Append investigation](append/) now narrows most of its error to
InRange and its software-double comparison helpers. InRange accounts for 118 of
126 excess modeled cycles in one selected call, and 177 of 197 in the other.
It includes a short replay and movable absolute-PC probes.

Confirm any candidate correction against the uninterrupted 256-input workload
and before. Do not fit one offset to make the total pass: the current total
already hides opposite errors. Keep the optimization check in place before
collecting more hardware comparisons.
