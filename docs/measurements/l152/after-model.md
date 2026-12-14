# random-short-retarget: after

Times use **32 MHz** and modeled flash wait states **[1]**.
Wait states are a model parameter, not a change to hardware registers.

**QEMU instruction trace with model(s) cortex-m3, not hardware timing.**
No interrupts, peripheral contention, or foreground scheduling delays are modeled.
The upper column is the largest modeled sample, not a WCET guarantee.

| Region | Samples | Mean estimated cycles | Modeled cycle range | Largest upper estimate (ms) |
|---|---:|---:|---:|---:|
| random-short-retarget-after | 256 | 75,882.4 | 55,090–92,777 | 2.8993 |

Budget comparison: all regions.
Largest upper estimate across these cases: **2.8993 ms**.
Compared with the **10 ms** budget: **fits these modeled cases**.
Calibrate against DWT measurements under the intended hardware load.

Compiler: `arm-none-eabi-gcc (xPack GNU Arm Embedded GCC x86_64) 12.3.1 20230626 -mcpu=cortex-m3 -mfloat-abi=soft -mthumb -Os -g -fno-lto -ffunction-sections -fdata-sections`. No LTO.

Input JSON SHA-256: `94ec37a9ef602db9c73a7dcfed6f95d480ef9245769eee825e02dab4270e36c1`.

ELF SHA-256: `a8aee6e82d260c4939de413e494e1b79160fa66e2960c589ecaceb354de41993`.
