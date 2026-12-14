# Locate the H750/model mismatch with CYCCNT prefixes

The largest servo errors come from copy loops, not cold cache refills. The
hardware runs the same loop instructions in fewer cycles than the model can
represent. drDRO also has a large error before it reaches floating-point code.
No model parameters were changed during this investigation.

## Measure prefixes, not densely interrupted intervals

All probes select input 1 (zero-based), after the first input has warmed the
caches. drDRO indexing selects global input 129: group `index-accelerate-cap`,
relative input 1. Hardware uses HSI 64 MHz, seven flash wait states, both caches
enabled, GCC 12.3.1 `-Os`, hard float. QEMU uses the unchanged M7/WS=3 model.

Three measurements distinguish program timing from debugger interference:

| Input | Uninterrupted DWT sample | Marker-only breakpoints | Dense internal breakpoints | Model point |
| --- | ---: | ---: | ---: | ---: |
| servo before / 1 | 28,956 | 28,978 | 29,219 | 36,102 |
| servo after / 1 | 8,779 | 8,801 | 9,276 | 10,041 |
| drDRO disabled / 1 | 209 | 230 | 312 coarse; 466 divide probes | 289 |
| drDRO indexing / 1 | 343 | 364 | not collected | 463 |

A stop/resume is not free. CYCCNT does not accumulate host-scale elapsed time
while halted, but debug entry/exit and pipeline disturbance change the count.
In particular, subtracting two densely probed timestamps does not measure an
isolated instruction's normal latency.

Instead, each `*-prefix-*.json` run has just one internal hardware breakpoint.
It records the prefix from `mark_begin` to that PC. Subtract prefixes from
separate runs to estimate a region without stopping inside it. `--first-hit`
disables a repeated point after its first selected hit. These are approximate
intervals: endpoints can differ in pipeline state/debug-entry drain. They are
not cycle-exact instruction latency measurements.

The servo single-point controls finish within 10–13 cycles of marker-only
runs. drDRO single-point controls finish within 10–23 cycles. The large copy-loop
gaps are much larger than these perturbations. All points use hardware
breakpoints, including AXI-SRAM PCs on this H750; cached code is not patched.

## Servo before: byte-copy loops dominate, with cancellation elsewhere

The two `Plan` calls to `memcpy` each copy 680 bytes. Both ELFs contain the same
byte-copy loop, not different library implementations:

```asm
ldrb.w r4, [r1], #1
strb.w r4, [r3, #1]!
cmp    r1, r2
bne    loop
```

| Region | Hardware prefix difference | Model difference | Model minus hardware |
| --- | ---: | ---: | ---: |
| First memcpy call, including call/return | 1,398 | 5,457 | +4,059 |
| Second memcpy call, including call/return | 1,397 | 5,457 | +4,060 |
| First byte loop only | 1,379 | 5,437 | +4,058 |

The loop executes 680 iterations / 2,720 instructions. Hardware takes about
2.03 cycles per iteration; the model charges about eight. Its lower estimate
is still 4,758 cycles, far above the observed 1,379.

The two copies overpredict by 8,119 cycles, larger than the whole marker-to-marker
overprediction of 7,124 cycles. The rest of the input therefore underpredicts
by approximately 995 cycles. The net mean error hides cancellation; reducing
all M7 opcode costs by a fitted constant would not address it.

Prefix PCs are `Plan+0x18` / `+0x1c` for copy 1, `Plan+0x166` / `+0x16a` for
copy 2, and `memcpy+0xe` / `+0x1a` for the byte loop. Offsets match both ELFs.

## Servo after: the unrolled word copy is also too expensive in the model

The first `CopyPlan` loop copies 672 bytes in 42 iterations, with four word
loads/stores per iteration. Hardware and QEMU disassemblies match, apart from
addresses. Each iteration executes 12 instructions: eight memory operations,
two pointer adds, a compare and a branch.

| Region | Hardware prefix difference | Model difference | Model minus hardware |
| --- | ---: | ---: | ---: |
| First CopyPlan call, including call/return | 314 | 734 | +420 |
| Second CopyPlan call, including call/return | 312 | 734 | +422 |
| First word-copy loop only | 294 | 711 | +417 |

Hardware executes the 504-instruction loop in 294 cycles: seven cycles per
iteration, about 1.71 instructions per cycle. The model's low/point/high for
this interval is 670/711/1,004. Even its lower estimate cannot represent this
throughput. There are no modeled refill stalls in this warm copy loop.

The two calls account for 842 cycles, about 68% of the 1,240-cycle marker-only
end-to-end difference on this input. The remaining approximately 398 cycles
are distributed outside these calls; they have not been attributed instruction
by instruction.

Prefix PCs are `Plan+0x14` / `+0x18` and `Plan+0x16e` / `+0x172` for the calls,
`CopyPlan` / `+0x40` for the first function body before its return, and
`CopyPlan+0xa` / `+0x30` for the first loop.

## drDRO: integer loop first, then FP/integration and branches

The ISR instruction layouts match at the same symbol-relative offsets. The
hardware ISR runs in AXI SRAM at `0x24000008`; the QEMU SRAM proxy begins at
`0x20000004`. The model charges zero refill stalls throughout both selected warm
inputs. `model-breakdown.json` records instruction counts and point-cost sums.

| Indexing interval | ISR offsets | Hardware prefix difference | Model difference | Model minus hardware |
| --- | --- | ---: | ---: | ---: |
| Prologue + four-channel integer loop | `+0` → `+0xa4` | 159 | 223 | +64 |
| Mode selection + FP acceleration path | `+0xa4` → `+0x152` | 106 | 127 | +21 |
| Motion integration | `+0x152` → `+0x18e` | 24 | 38 | +14 |
| Step-output path | `+0x18e` → `+0x34e` | 9 | 24 | +15 |
| Tail before register restore/return | `+0x34e` → `+0x36e` | 16 | 22 | +6 |
| **ISR entry to return instruction** | | **314** | **434** | **+120** |

The integer section executes 143 instructions. Its modeled 223 cycles include
123 cycles of loads/stores (including the initial register save), 29 cycles
for CBZ/BNE, and 24 cycles for four SDIVs. These are additive costs; no M7 issue
or dependency scheduling overlaps them. This section alone accounts for over
half of the 120-cycle interior overprediction.

The disabled input reaches the same integer loop with the same 159-cycle
hardware prefix difference versus 223 modeled. Its short mode-selection path
is 5 versus 15 cycles, and its tail is 14 versus 22. Thus its interior gap is
already present without entering the FP arithmetic paths.

The indexing FP interval contains two VDIVs charged 16 cycles each and many
FP moves/converts/compares/VMRS charged three cycles each. Its 21-cycle net gap
is real at the block level; these probes do not determine individual FP
latencies or how much overlaps with other work.

Dense divide probes read numerator 0 and denominator 3 in each disabled-loop
SDIV. They also inflate the complete input to 466 cycles. Separate first-hit
prefixes around the first SDIV differ by nine cycles, and adjacent MLS
prefixes can even differ by zero. These are evidence of endpoint/pipeline
sensitivity, not a basis for replacing the model's SDIV cost with a measured
single-instruction constant.

The outside-ISR markers differ too: hardware's indexing marker-only total is
364, not the 343-cycle uninterrupted sample, while the model is 463. Debug and
marker boundaries partly offset the interior error; do not treat the 120-cycle
interior sum as an exact decomposition of the uninterrupted 120-cycle total
gap merely because these numbers happen to agree.

## What this establishes

The copy-loop evidence rules out flash wait states or cold-cache refill alone
as the explanation. Matching instructions complete at greater than one
instruction per cycle, while `count.py:cost` adds mostly scalar per-instruction
costs and charges a fixed refill-like penalty for taken branches. Its M7 lower
band shares those structural limits. `m7.py` models cache lines, but not issue
pairing, overlap, branch prediction, or a general load/store pipeline.

The measured throughput is consistent with the M7 exploiting those missing
mechanisms. These experiments do not uniquely separate dual issue from branch
prediction and load/store overlap. They do establish that this is a model
structure problem in warm loops, not something fixed by merely selecting
another flash wait-state value or widening a divide-latency band.

Next modeling work should start with the two observed loops and independent
controls for branch behavior and load/store pairing. It should retain the
non-copy regions as checks against worsening the cancellation seen in servo
before. No global cost multiplier or new default profile is justified yet.

## Repeat and inspect

Raw JSON files in this directory preserve all controls and prefix timestamps.
`provenance.json` hashes the hardware/model ELFs, model PC streams and relevant
sources. Hardware JSON files include audits and compiler switches. Build
artifacts remain under `build/device-model/h750/{before,after,drdro}`.

Upload the appropriate fixture with `run.py --env m7_h750` first. For example:

```sh
python3 harness/device/run.py examples/servo-isr/after --env m7_h750 --output build/device/h750/after.json
python3 harness/device/trace_calls.py examples/servo-isr/after/.pio/build/m7_h750/firmware.elf \
  --board h750 --sample 1 --first-hit --functions copy_loop=CopyPlan+0xa \
  --verify-image --output build/device/h750/after-loop-prefix.json
# Repeat separately at copy_loop_end=CopyPlan+0x30, then subtract prefixes.
```

Generate a model PC stream using the example runner with `QB_CPU=m7 QB_WS=3
QB_DEVICE_CHECK=1 QB_PC_TRACE=/absolute/path/to/benchmark.pcs`, and the pinned
PlatformIO compiler via `QB_TOOLCHAIN`. Replay with:

```sh
python3 harness/count.py build/device-model/h750/after/benchmark.elf - \
  build/device-model/h750/after/benchmark.out --cpu m7 --ws 3 \
  --pc-trace build/device-model/h750/after/benchmark.pcs \
  --event-sample 1 --event-bands --call-events build/device/h750/after-loop-model.json \
  --event-symbol copy_loop=CopyPlan+0xa --event-symbol copy_loop_end=CopyPlan+0x30
```

The model records every loop-header hit; use the first header and first loop
exit for comparison with the first-hit hardware prefixes. Never compare the
last header with the first exit or mix inputs. For drDRO, use `--group` and
`--groups benchmark.out` on hardware; select global `--event-sample 129` for
indexing input 1 in the model. Recheck offsets after any code or compiler change.
