# drDRO ISR: M3/soft-float experiment

Times use **100 MHz** and modeled flash wait states **[1]**.
Wait states are a model parameter, not a change to hardware registers.

**QEMU instruction trace with model(s) cortex-m3, not hardware timing.**
No interrupts, peripheral contention, or foreground scheduling delays are modeled.
The upper column is the largest modeled sample, not a WCET guarantee.

| Region | Samples | Mean estimated cycles | Modeled cycle range | Largest upper estimate (ms) |
|---|---:|---:|---:|---:|
| disabled | 64 | 305.0 | 266–408 | 0.0041 |
| fractional-sync | 64 | 802.9 | 663–960 | 0.0096 |
| index-accelerate-cap | 64 | 1,654.2 | 1,209–1,963 | 0.0196 |
| negative-jog | 64 | 1,413.1 | 1,053–1,702 | 0.0170 |
| jog-stop | 64 | 1,285.9 | 888–1,627 | 0.0163 |

Budget comparison: all regions.
Largest upper estimate across these cases: **0.0196 ms**.
Compared with the **10 ms** budget: **fits these modeled cases**.
Calibrate against DWT measurements under the intended hardware load.

Compiler: `arm-none-eabi-gcc (xPack GNU Arm Embedded GCC x86_64) 12.3.1 20230626 -mcpu=cortex-m3 -mfloat-abi=soft -mthumb -Os -g -fno-lto -ffunction-sections -fdata-sections`. No LTO.

Input JSON SHA-256: `2dbe2c8676aa454a80f82b2c41df924ee6442e7723d3042db6c3e8581d117b55`.

ELF SHA-256: `c1d15c14082c5147e2a6cea4b06bcfa48e0f597768b49a71a9b4eaa12a26825e`.
