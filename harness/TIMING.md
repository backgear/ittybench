# Estimate cycles without mistaking them for hardware timing

The trace tells us which instructions ran. A separate model estimates their
cost. Start with the [profile comparison](../docs/cycle_model_comparison.md),
then read the [M3](../docs/m3.md), [M4F](../docs/m4.md), or
[M7](../docs/m7.md) rules. See [using estimates](../docs/using_estimates.md) for
how to interpret the results.

## Intent and limits shared by all profiles

Point estimates aim to allow for variable instruction costs, not promise an
exact result or a one-sided error. An arithmetic overestimate can cancel a
memory underestimate in a total. Neither a close total nor a wide modeled band
proves that each component is accurate.

**None of the profiles simulates the complete load/store bus.** Fetch and
literal-cache proxies do not model general data-bus arbitration, bandwidth,
address-dependent data wait states, or all instruction/data contention. Copy
loops may be underestimated, even by their estimated upper costs. The upper
column is not a WCET guarantee.

The measured L152 `CopyPlan` loop is one such underestimate, not a universal
`memcpy` correction factor or proof that bus contention is its only cause.
Instruction ordering, load/store rules, and branch refill assumptions also
matter. Calibrate against a physical board before using absolute estimates to
make real-time decisions.

## Compare with recorded hardware measurements

The [servo](../examples/servo-isr/TIMINGS.md) and
[drDRO](../examples/drdro-isr/TIMINGS.md) records compare marked workloads with
hardware. The [board-validation runner](device/README.md) uses ST-LINK/GDB to
collect samples and regenerate reports. Records retain their model revision,
compiler flags, and clock configuration; they are not automatically measurements
of the current model.

## Replay the historical M3 SRAM experiment

`count.py --m3-sram-fetch` preserves the earlier replay-only experiment used by
the saved L152 investigation: each new SRAM instruction word costs one cycle,
and resolved SRAM literals do not pay flash wait states. Exporting this model
or using aggregated plugin counts is rejected. See the
[drDRO investigation](../examples/drdro-isr/MISMATCH.md) for its saved evidence.

The current default M3 model instead separates flash prefetch from sequential
SRAM fetches and includes a load/store contention proxy. Python replay and the
QEMU plugin implement the same default rules. The historical option is retained
for reproducibility, not as a more accurate alternative or a complete bus model.
