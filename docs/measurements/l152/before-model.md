# random-short-retarget: before

Times use **32 MHz** and modeled flash wait states **[1]**.
Wait states are a model parameter, not a change to hardware registers.

**QEMU instruction trace with model(s) cortex-m3, not hardware timing.**
No interrupts, peripheral contention, or foreground scheduling delays are modeled.
The upper column is the largest modeled sample, not a WCET guarantee.

| Region | Samples | Mean estimated cycles | Modeled cycle range | Largest upper estimate (ms) |
|---|---:|---:|---:|---:|
| random-short-retarget-before | 256 | 500,024.2 | 427,804–543,836 | 16.9949 |

Budget comparison: all regions.
Largest upper estimate across these cases: **16.9949 ms**.
Compared with the **10 ms** budget: **does not fit**.
Calibrate against DWT measurements under the intended hardware load.

Compiler: `arm-none-eabi-gcc (xPack GNU Arm Embedded GCC x86_64) 12.3.1 20230626 -mcpu=cortex-m3 -mfloat-abi=soft -mthumb -Os -g -fno-lto -ffunction-sections -fdata-sections`. No LTO.

Input JSON SHA-256: `0438c0fde6022df2a187313008803a1c2818e89a00215e51d15af3ef7f95b2be`.

ELF SHA-256: `9488788cbef532ed86c59884b3e6ec6d905cd60f2bf8c2a777dd9353b19d4353`.
