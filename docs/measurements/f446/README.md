## F446 / Cortex-M4F on-device validation

**0/7 regions meet the 1% mean-error target.**

These are measurements of the example workloads, not instruction microbenchmarks.

| Region | Measured mean (min–max), cycles | Model mean (mean low–high), cycles | Band width | Mean inside; samples inside | Δ from model mean | Within 1% |
|---|---:|---:|---:|---:|---:|---:|
| random-short-retarget-before | 470,893.0 (458,686–483,027) | 508,392.5 (446,342.7–542,497.5) | 18.91% | yes; 256/256 | -7.38% | no |
| random-short-retarget-after | 72,908.0 (61,606–83,458) | 78,278.7 (68,023.4–84,060.3) | 20.49% | yes; 256/256 | -6.86% | no |
| disabled | 402.3 (402–419) | 411.1 (378.1–522.1) | 35.03% | yes; 64/64 | -2.15% | no |
| fractional-sync | 494.0 (488–504) | 523.0 (481.0–653.6) | 33.02% | yes; 64/64 | -5.53% | no |
| index-accelerate-cap | 561.6 (554–574) | 608.7 (543.8–771.8) | 37.46% | yes; 64/64 | -7.73% | no |
| negative-jog | 548.1 (539–561) | 590.8 (527.9–750.6) | 37.70% | yes; 64/64 | -7.22% | no |
| jog-stop | 537.0 (523–562) | 579.8 (519.6–736.8) | 37.46% | yes; 64/64 | -7.38% | no |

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

STM32F446 (device ID 0x421, 512 KiB flash), HSI/PLL at 100 MHz,
voltage range 1, three flash wait states, prefetch and I/D caches enabled.
The comparison uses the F411-style M4F model, not a calibrated F446 model.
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
existing m4f model with `QB_WS=3`. The load/store bus is not modeled.
The raw empty-marker cost is recorded in each hardware JSON and is not subtracted;
no fitted offsets or model parameters were used. Empty-marker timing is only a
diagnostic: it does not isolate all wrapper overhead in a nonempty call.

See [the runner instructions](../../../harness/device/README.md) to repeat the runs.
Raw samples and model series are in this directory; ELF hashes, compiler comments
and QEMU provenance are recorded alongside them.
