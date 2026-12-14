# random-short-retarget: after

Times use **32 MHz** and modeled flash wait states **[3]**.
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
| random-short-retarget-after | 256 | 78,278.7 | 56,887–96,135 | 3.0042 |

## Modeled memory events (mean per marked call)

| Region | I hits | I misses | D hits | D misses | Flash stall cycles | SRAM fetch cycles |
|---|---:|---:|---:|---:|---:|---:|
| random-short-retarget-after | 52311.24 | 3463.86 | 169.42 | 36.87 | 10502.17 | 0.00 |

Cache events are estimates; D events cover resolved PC-relative flash literals only.
Cache state survives marker boundaries and includes unmeasured setup.

Budget comparison: all regions.
Largest upper estimate across these cases: **3.0042 ms**.
Compared with the **10 ms** budget: **fits these modeled cases**.
Calibrate against DWT measurements under the intended hardware load.

Compiler: `arm-none-eabi-gcc (xPack GNU Arm Embedded GCC x86_64) 12.3.1 20230626 -mcpu=cortex-m4 -mfpu=fpv4-sp-d16 -mfloat-abi=hard -mthumb -Os -g -fno-lto -ffunction-sections -fdata-sections`. No LTO.

Input JSON SHA-256: `aebc537362f7576f82520b5ba9c76849f01fcd5e35e52413d75295c8d6118c41`.

ELF SHA-256: `bbd88bb243994b27152986ceda12edd416d79bc8c942533c2c4371fddf0c9bb0`.
