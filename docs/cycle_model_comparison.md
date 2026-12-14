# Compare Cortex-M cycle models

QEMU supplies an executed instruction stream, not Cortex-M cycle timings.
The harness assigns base costs and modeled fetch stalls to that stream.
Use the result to compare code generation and locate expensive paths; check
absolute times against CYCCNT on the actual board.

The difficult part is not counting instructions. It is deciding which costs
can overlap. The models add instruction costs without a full pipeline or
resource scheduler. Repeatable stepped costs, conservative instruction bands,
and simplified fetch rules can therefore give the wrong whole-program time.
A small total error can also hide overestimated and underestimated functions.

## Hardware capabilities are not the model's schedule

| Profile / boards | Hardware issue | HW FP32 arithmetic | HW FP64 arithmetic | HW FP multiply | Float ABI |
|---|---|---|---|---|---|
| [M3](m3.md) / L152 | Single | No | No | None | Soft |
| [M4F](m4.md) / F446, L431 | Single | Yes | No | `VMUL.F32` | Hard |
| [M7](m7.md) / H750, H723 | Up to two eligible instructions | Yes | Yes | `VMUL.F32`, `VMUL.F64` | Hard |

These describe the boards and build profiles we use, not every optional
configuration of each Cortex-M core. All three timing models remain
single-issue/additive; the M7 model does not schedule hardware dual issue.
Two-wide hardware does not mean every instruction pair can execute together.

Hard float is an ABI choice: `-mfloat-abi=hard` allows FP arguments/results in
FPU registers. It does not itself establish which precisions the FPU supports.
M4F selects `-mfpu=fpv4-sp-d16`; M7 selects `-mfpu=fpv5-d16` with hardware
double precision. M3 uses `-mfloat-abi=soft` and software FP32/FP64 helpers.

All three have hardware integer multiplication. `MUL` and `UMULL` are not FP
operations; UMULL's 64-bit result is not evidence of hardware double-precision
floating point. Likewise, D-register loads/moves on M4F do not provide FP64
arithmetic. `VMUL` is scalar FP multiplication here, not a general SIMD/vector
engine.

Precision follows the compiled expression. For example, an unsuffixed `1.0`
is a double, while `1.0f` is a float; promotion can introduce software-double
work on M3/M4F. Inspect disassembly rather than assuming the variable's declared
type determines every intermediate operation.

## Choose a profile, then keep the comparison consistent

| Profile | Build/collect | Replay | Default flash wait states |
|---|---|---|---:|
| M3 | `QB_CPU=m3` | `--cpu m3` | 2 |
| M4F | `QB_CPU=m4f` | `--cpu m4f` | 3 |
| M7 | `QB_CPU=m7` | `--cpu m7` | 3 |

Use `QB_WS` for collection and `--ws` for replay. Keep CPU, wait states, ELF,
and trace consistent. Selecting another profile does not rebuild an existing
ELF; it cannot turn software-double helpers into hardware FP64 instructions.

Defaults are modeling inputs, not discovered board settings. The ELF does
not establish voltage, clock, flash configuration, or memory-bus behavior.
`--ws 0` removes the modeled flash waits; it does not move code to SRAM or
simulate an SRAM bus.

Profile details, current measured errors, and investigation targets live in:

- [M3 accuracy and model rules](m3.md).
- [M4F accuracy and model rules](m4.md).
- [M7 accuracy and model rules](m7.md).
- [Hardware collection guides](README.md#hardware-collection).

## Know what the trace does not tell you

The PC stream resolves branch direction, but not prediction state, general
data addresses, data-bus contention, or complete register readiness. IT
predicate outcomes are not recovered by these timing rules. Costs for
unmeasured instructions and contexts can fall back to a broader class.

M7 collection additionally records integer division operands. Keep
`PC_TRACE.divs` with its PC trace; replay discovers it automatically or accepts
`--division-trace FILE`. Without operands, legacy traces use fallback divide
costs and report `division_mode: fallback`. Even `division_mode: operands`
does not mean every operand bucket has been calibrated. Instruction logs
expose the bucket and calibration status.

The memory models track instruction fetch and resolved PC-relative literals,
not the memory reached through arbitrary pointers. Cache state survives
markers: untimed startup, setup, and audits can warm or evict it. Hit counters
are modeled line probes, not measured bus transactions. SRAM fetch penalties
are included in total cycles but excluded from `mean_flash_stall`.

Memory placement must be interpreted through the chosen profile. In
particular, M7's `0x20000000` code range is a cached AXI-SRAM proxy, although
that address is DTCM on real H7 parts. It does not model actual ITCM/DTCM
placement. Board names do not make QEMU a peripheral or memory-system emulator
for those boards.

## Use comparisons, not guaranteed upper limits

Relative changes are useful when the instruction mix and execution conditions
stay similar. We aim for a slight overestimate to help with ISR budgets, but
that intent does not establish a maximum execution time. See
[using estimates for ISR budgets](using_estimates.md) for interpreting bands,
checking headroom, and deciding when hardware validation is needed.

Do not compare the elapsed time of the QEMU process with modeled core cycles.
Do compare matching hardware inputs, compiler settings, and optimization levels.
Record ELF and source hashes: a profile name alone does not identify every
model revision. Plugin/replay agreement checks implementation consistency,
not whether the shared rules match hardware.

## Let normal execution decide accuracy

Uninterrupted self-timing, marker-only controls, breakpoint intervals, and
single-step deltas have different boundaries and observer effects. An empty
marker cost does not isolate all overhead in a nonempty call. A halted
counter does not prove that resuming leaves pipelines and memory state intact.

Take interval endpoints from the same reset, preserve raw captures, and use
independent controls. Treat short debugger intervals as localization aids
until normal execution confirms the hypothesis. M7's assumed eleven-cycle
stepping subtraction is not a universal debugger correction and must not be
copied onto M3/M4 measurements.

A useful change explains a local discrepancy and improves complete workloads
without worsening an opposing error elsewhere. Do not use a fitted global
scale or offset to hide a missing mechanism.
