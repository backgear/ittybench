# Compare cached H750 execution with the M7 cycle model

**The latest FP32-updated comparison is in [step-mean-v3-fp32/](step-mean-v3-fp32/).**
Earlier comparisons are in [step-mean-v3-q4/](step-mean-v3-q4/) and
[step-median-v2/](step-median-v2/).
The table below preserves the original model results.

The [breakpoint/CYCCNT investigation](investigation/) locates the main servo
errors in warm copy loops and the largest drDRO error in its integer loop.

Enabling both caches makes all measured region means lower than the model's
point estimates. Both servo workloads fall inside the estimated bands for every
input; all five drDRO workloads fall outside their corresponding bands.

All three firmware audits passed, including matching servo digests. SCB_CCR
reads `0x70200`, confirming I-cache and D-cache enabled. CMSIS invalidates the
caches before enabling them; cache state then survives across workload inputs.
HSI remains 64 MHz, FLASH_ACR remains `0x37` (seven wait states), and interrupts
and SysTick remain disabled. Empty-marker costs are 26, 31 and 19 cycles for
before, after and drDRO, respectively; they are not subtracted.

| Region | Hardware mean cycles | Model point mean | Model mean low–high | Point error | Samples inside band |
| --- | ---: | ---: | ---: | ---: | ---: |
| servo before | 29,773.34 | 36,923.83 | 28,296.23–48,670.68 | +24.02% | 256/256 |
| servo after | 8,038.52 | 9,050.32 | 6,497.41–12,524.02 | +12.59% | 256/256 |
| disabled | 208.80 | 290.25 | 257.25–398.25 | +39.01% | 0/64 |
| fractional-sync | 265.84 | 386.89 | 333.89–525.55 | +45.53% | 0/64 |
| index-accelerate-cap | 334.02 | 459.20 | 367.20–644.23 | +37.48% | 0/64 |
| negative-jog | 311.67 | 441.25 | 356.11–617.69 | +41.58% | 0/64 |
| jog-stop | 303.38 | 430.62 | 350.98–601.56 | +41.94% | 0/64 |

Point error is `100 * (model - hardware) / hardware`. Coverage compares each
hardware input with its corresponding model low/high estimate, not the averaged
band. No region meets the 1% mean-error target. The bands estimate instruction
costs; they are not statistical confidence intervals or WCET bounds.

The model series are the unchanged `../{before,after,drdro}-model.json` files:
GCC 12.3.1, `-Os`, hard float, `QB_CPU=m7`, `QB_WS=3`. No tuning or fitted offsets
were applied. Hardware uses the same compiler, optimization and inputs, with
separate startup, instrumentation and address layout. The drDRO hardware ELF
places its RAM code and data in AXI SRAM at `0x24000000`.

Caches now agree at the enabled/disabled level, but the hardware is still not
the model's assumed 550 MHz core / 275 MHz bus, three-wait-state H723 setup.
The model also omits dual issue, integer/FPU overlap and general data-bus costs.
This comparison alone does not identify which missing mechanisms cause the
remaining errors.

Repeat using the commands in the parent report; current H7 firmware enables
both caches. Raw hardware samples, register snapshots and ELF hashes are in
this directory. The parent directory preserves the cache-disabled measurements.
