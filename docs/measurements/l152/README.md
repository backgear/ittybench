## L152 / Cortex-M3 on-device validation

**1/7 regions meet the 1% mean-error target.**

These are measurements of the example workloads, not instruction microbenchmarks.

| Region | Measured mean (min–max), cycles | Model mean (mean low–high), cycles | Band width | Mean inside; samples inside | Δ from model mean | Within 1% |
|---|---:|---:|---:|---:|---:|---:|
| random-short-retarget-before | 496,562.8 (482,020–511,432) | 500,024.2 (439,746.7–529,115.6) | 17.87% | yes; 256/256 | -0.69% | yes |
| random-short-retarget-after | 75,027.9 (63,142–85,705) | 75,882.4 (65,282.9–81,332.8) | 21.15% | yes; 256/256 | -1.13% | no |
| disabled | 405.0 (405–405) | 305.0 (266.0–408.0) | 46.56% | yes; 64/64 | +32.79% | no |
| fractional-sync | 885.2 (878–899) | 802.9 (667.9–948.6) | 34.95% | yes; 64/64 | +10.25% | no |
| index-accelerate-cap | 1,702.0 (1,544–1,790) | 1,654.2 (1,349.0–1,873.6) | 31.71% | yes; 64/64 | +2.89% | no |
| negative-jog | 1,473.5 (1,343–1,559) | 1,413.1 (1,157.4–1,617.0) | 32.52% | yes; 64/64 | +4.28% | no |
| jog-stop | 1,356.8 (1,150–1,500) | 1,285.9 (1,053.4–1,480.0) | 33.17% | yes; 64/64 | +5.51% | no |

Point estimates aim to err slightly high for highly variable instruction costs,
not to reproduce every operand-dependent latency or pipeline interaction. This
is an intent, not a guarantee that every instruction or region is overestimated.

None of the profiles models the load/store bus: generic instruction costs and
limited fetch/literal-cache proxies do not simulate data-bus arbitration,
address-dependent data wait states, bandwidth, or instruction/data contention.
Consequently `memcpy` and other copy loops may be underestimated. This can affect
the point estimate and the estimated upper bound, because both share the same
missing bus costs. The upper estimate is a model ceiling, not a measured bound,
statistical confidence limit, or WCET guarantee.

STM32L152, HSI/PLL at 32 MHz, voltage range 1, one flash wait state,
64-bit flash access and prefetch enabled.
GCC 12.3.1, `-Os`, no LTO.
Interrupts are disabled. Code runs from flash except the drDRO `.RamFunc` ISR,
which runs from SRAM. The board has no physical motion peripherals under test.

The measured range is the minimum and maximum of the workload samples in one run,
not repeated-run uncertainty or a WCET bound. Each servo variant has 256 inputs;
each drDRO region has 64 calls. All existing audits passed.

Model low/high are per-input cost estimates, not statistical confidence bounds.
The table averages the lower and upper estimates separately so its band describes
the mean, rather than mixing an easiest-input low with a hardest-input high.
`Band width = 100 × (mean high − mean low) / model mean` (full width, not ±).
`Δ = 100 × (measured mean − model mean) / model mean`.
`Within 1%` requires `100 × abs(model mean − measured mean) / measured mean ≤ 1`.
Sample coverage compares each hardware sample with its corresponding model band.

We measure whole marked regions with their actual instruction ordering. We are
not hammering one instruction to measure an isolated instruction cost: dependencies,
branches, loads, flash fetches, and contention are interleaved as the workload runs.
A model need not reproduce every pipeline or contention mechanism if it predicts
these regions within 1%; that accuracy must be checked against measurements.
Even a future pass would validate these examples and configurations, not all code.

Hardware and QEMU use separate ELFs with the same compiler, optimization and fixture
inputs, but different startup, marker instrumentation and flash layout. This is an
end-to-end check, not a claim that every instruction address matches. QEMU uses the
existing m3 model with `QB_WS=1`. The load/store bus is not modeled.
The raw empty-marker cost is recorded in each hardware JSON and is not subtracted;
no fitted offsets or model parameters were used. Empty-marker timing is only a
diagnostic: it does not isolate all wrapper overhead in a nonempty call.

See [the runner instructions](../../../harness/device/README.md) to repeat the runs.
Raw samples and model series are in this directory; ELF hashes, compiler comments
and QEMU provenance are recorded alongside them.
