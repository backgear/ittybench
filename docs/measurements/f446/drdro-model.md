# drDRO ISR: STM32F411/M4F estimated costs (uncalibrated)

Times use **100 MHz** and modeled flash wait states **[3]**.
Wait states are a model parameter, not a change to hardware registers.

**QEMU instruction trace with model(s) stm32f411-estimate-v1, not hardware timing.**
No interrupts, peripheral contention, or foreground scheduling delays are modeled.
The upper column is the largest modeled sample, not a WCET guarantee.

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

| Region | Samples | Mean estimated cycles | Modeled cycle range | Largest upper estimate (ms) |
|---|---:|---:|---:|---:|
| disabled | 64 | 411.1 | 378–528 | 0.0053 |
| fractional-sync | 64 | 523.0 | 475–667 | 0.0067 |
| index-accelerate-cap | 64 | 608.7 | 536–779 | 0.0078 |
| negative-jog | 64 | 590.8 | 518–759 | 0.0076 |
| jog-stop | 64 | 579.8 | 506–771 | 0.0077 |

## Modeled memory events (mean per marked call)

| Region | I hits | I misses | D hits | D misses | Flash stall cycles | SRAM fetch cycles |
|---|---:|---:|---:|---:|---:|---:|
| disabled | 3.98 | 0.02 | 0.98 | 0.02 | 0.09 | 138.00 |
| fractional-sync | 4.00 | 0.00 | 0.98 | 0.02 | 0.05 | 165.64 |
| index-accelerate-cap | 4.00 | 0.00 | 1.00 | 0.00 | 0.00 | 193.20 |
| negative-jog | 4.00 | 0.00 | 1.00 | 0.00 | 0.00 | 191.91 |
| jog-stop | 4.00 | 0.00 | 1.00 | 0.00 | 0.00 | 187.78 |

Cache events are estimates; D events cover resolved PC-relative flash literals only.
Cache state survives marker boundaries and includes unmeasured setup.

Budget comparison: all regions.
Largest upper estimate across these cases: **0.0078 ms**.
Compared with the **10 ms** budget: **fits these modeled cases**.
Calibrate against DWT measurements under the intended hardware load.

Compiler: `arm-none-eabi-gcc (xPack GNU Arm Embedded GCC x86_64) 12.3.1 20230626 -mcpu=cortex-m4 -mfpu=fpv4-sp-d16 -mfloat-abi=hard -mthumb -Os -g -fno-lto -ffunction-sections -fdata-sections`. No LTO.

Input JSON SHA-256: `540bc0ccdb3df3a899da741efc08a7c827b0510e3ffa9818e9cdb54e7e28ef4d`.

ELF SHA-256: `0c4836b93264f27855bfb64031d91162b6a953f1188b47bf6f8b502d0ffa8637`.
