# Locate the drDRO timing mismatch

The saved L152 underestimate points to a missing SRAM instruction-fetch cost,
not one unusually expensive arithmetic opcode. A replay-only fetch correction
puts all 320 saved ISR samples inside the accepted −10%..+1% window. The default
M3/plugin model has **not** been changed.

The connected board during this investigation was an F446, not the L152. We
validated the movable-PC tool on that board and used the original recorded L152
hardware samples for the M3 experiment. These are two distinct pieces of evidence.

## Move breakpoints within a named scenario

From any directory, using the checkout's script path:

```sh
./harness/device/probe_drdro.sh f446 --prepare --group index-accelerate-cap
# Subsequent probes reuse the firmware and model trace; no rebuild is needed:
./harness/device/probe_drdro.sh f446 --group index-accelerate-cap --sample 0 \
  --points entry=SynchroRefreshTimerIsr \
           encoders=SynchroRefreshTimerIsr+0x38 \
           motion=SynchroRefreshTimerIsr+0xa6 \
           return=SynchroRefreshTimerIsr+0x376
# Marker-only control, with no internal stops:
./harness/device/probe_drdro.sh f446 --group index-accelerate-cap --points
```

Default output: `build/device/drdro-probes/BOARD/GROUP-SAMPLE/events.md`, with
hardware/model events, verified ELF hashes, exact PCs, and replay data alongside.
The default movable points are ISR entry and its return instruction, discovered
from each disassembly rather than assuming equal hardware/model addresses.

`--group` selects one of the five scenarios; `--sample` selects an input within
that scenario. For example, `index-accelerate-cap` input zero is global marked
sample 128. `--values 'speed=state.shared.servo.currentSpeed'` records a scalar at
each stop. Common labels can map different absolute layouts:

```
--hardware-points label=0xHARDWARE_PC ...
--model-points    label=0xMODEL_PC ...
```

The F446 offsets above belong to the recorded GCC 12.3.1 hard-float build. Do not
reuse them on the M3 build: soft-float code has different offsets. Use the default
entry/return probe first, then inspect that build's disassembly.

The full `validate.sh BOARD` rerun now automatically retains the drDRO PC trace,
probes disabled and indexing inputs, and publishes their reports under
`docs/measurements/BOARD/drdro-probes/`. `TIMINGS.md` still uses uninterrupted RAM
samples, not the more intrusive probe timings.

## SRAM requires software breakpoints

`SynchroRefreshTimerIsr` runs in `.RamFunc` at `0x20000004`. The FPB instruction
breakpoints on these M3/M4 cores do not cover that SRAM address range. The tool
therefore uses software BKPTs for SRAM PCs and hardware breakpoints for flash
markers. RAM patches are restored by GDB; no flash breakpoint patching is needed.

Internal breakpoints are disabled until the selected input begins. This also
avoids startup's `.RamFunc` copy overwriting installed software breakpoints.
Earlier begin-marker hits are ignored by GDB, but may still halt/resume the core;
this is not a claim of an entirely undisturbed prefix. The model prefix retains
all preceding setup and inputs so its fetch state is not restarted at the probe.

Software-breakpoint step-over can materially change timing. For the recorded
F446 disabled input zero:

- Uninterrupted DWT runner: **419 cycles**.
- Flash markers only: **418 cycles**.
- ISR entry/return software breakpoints: **413 cycles**.
- Breakpoints bracketing each encoder divide plus tail points: **448 cycles**.

There is no universal offset to subtract. In particular, the last placement
records six cycles between a divide and its next instruction; that is **not** a
calibrated divide latency. Treat single-instruction stops as localization aids,
then confirm the interval with no intervening breakpoints.

## F446: the remaining mismatch is conservative

The F446 uses the F411-style M4F model as a proxy, at 100 MHz, three flash wait
states, prefetch/I/D caches enabled, hard float, `-Os`, and interrupts disabled.
Its normal point estimates are above the measured drDRO means by about 2–8%.

Coarse probes in indexing input zero partition the excess:

| Interval | Hardware cycles | Model cycles | Hardware − model |
|---|---:|---:|---:|
| Encoder-loop backedge to next iteration | 69 | 73 | −4, three repeated intervals |
| Motion dispatch to ISR return instruction | 207 | 252 | −45 |
| Common FP preparation: ISR+0xb2 to ISR+0xfa | 63 | 78 | −15 |

The FP preparation interval measures 63 cycles both when the starting speed is
zero and when it is one. Thus a special zero-numerator divide path does not
explain that interval's 15-cycle difference. The model deliberately serializes
FP costs and assigns ordinary FP operations 2 cycles in a 1–3 cycle band; it has
no operand/dependency scoreboard or execution/fetch overlap model. This is a
conservative approximation, not evidence for reducing one global opcode cost.
No M4F model costs were changed.

Raw snapshots and marker-only controls:
[`docs/measurements/f446/drdro-investigation`](../../docs/measurements/f446/drdro-investigation/).
New automatic entry/return reports are stored separately under `drdro-probes`.

## L152: SRAM was being treated like flash

The old M3 replay applies its 64-bit flash line/prefetch rules to all instruction
PCs, including the SRAM ISR. It also charges flash wait states for its SRAM
literal pool. The M4F model already distinguishes SRAM instruction fetch from
flash fetch; its existing proxy charges one cycle per newly fetched 32-bit word.

We applied that same word-fetch proxy to the **unchanged M3 instruction trace**:

- SRAM instructions use one cycle per new word, including straddling Thumb
  instructions, rather than flash prefetch rules.
- SRAM literals no longer pay flash wait states.
- Flash-resident code, including the software-float helpers, keeps the M3 flash
  model. There is no fitted multiplier, per-group offset, or compiler change.

| Region | Saved actual mean | Default estimate | SRAM-fetch experiment | Actual vs experiment |
|---|---:|---:|---:|---:|
| disabled | 405.00 | 305.00 | 426.00 | −4.93% |
| fractional-sync | 885.22 | 802.92 | 935.89 | −5.41% |
| index-accelerate-cap | 1,702.05 | 1,654.25 | 1,796.22 | −5.24% |
| negative-jog | 1,473.55 | 1,413.08 | 1,552.69 | −5.10% |
| jog-stop | 1,356.81 | 1,285.91 | 1,424.89 | −4.78% |

Every one of the **320 saved samples** falls within −10%..+1% relative to the
experimental point estimate; individual differences range from about −6.2% to
−4.0%. Estimated upper means, per-group coverage, and input hashes are in the
[generated experimental report](../../docs/measurements/l152/drdro-sram-analysis/summary.md).

Reproduce this without a connected L152:

```sh
./harness/device/probe_drdro.sh l152 --saved-analysis \
  --output build/device/l152-sram-analysis
```

This first checks that the saved ELF/trace exactly reproduces the original
baseline sample series, then replays with `--m3-sram-fetch`. It needs the model
artifacts under `build/device-model/l152/drdro`, or the original extracted
`build/drdro-isr/m3` artifacts. It uses existing hardware records, not fresh timing.

With the L152 reconnected, `probe_drdro.sh l152 --prepare` can collect fresh
boundary probes; add `--m3-sram-fetch` to compare them with the experimental replay.
The experimental option is intentionally rejected for plugin export, aggregated
plugin input, and other CPUs. Promoting it requires matching plugin support and
parity tests. This evidence supports the missing-fetch explanation; a new L152
local probe is still needed before claiming the exact stall mechanism is proved.

## A separate text-trace counting bug

Repeated parity tests exposed an intermittent extra instruction in QEMU's text
trace, unrelated to hardware latency. QEMU logs a TB before its prologue can
reject execution; a following `Stopped execution of TB chain before ...` message
means the preceding block did not execute. The old reader counted that entry and
the eventual retry. The plugin/compact-PC trace did not.

The text reader now delays one entry and discards an explicitly rejected block,
checking its host TB address. It does not deduplicate repeated guest PCs, which
can represent real loops. A captured failing log now exactly matches the plugin;
four regression tests cover rejection and genuine repeats. The complete 44-test
suite passed on three consecutive runs after this fix. The hardware comparisons
and SRAM experiment use plugin/compact-PC data and are unaffected by this bug.

Instruction-fetch accounting is not a load/store-bus simulation. Data contention,
wait states and pipelining can still make copy-heavy code underestimate, even
with this correction. Neither profile's high estimate is a WCET guarantee.
