# H750 baseline cycle counts

**The cache-enabled rerun and model comparison are in [cached/](cached/).**
The records below preserve the initial cache-disabled run. Current H7 firmware
enables both caches, so repeating the commands now produces cached results.

These runs measure all three fixtures on the connected STM32H750 using DWT
CYCCNT. All fixture audits passed. They establish a hardware baseline, not a
comparison against the cached H723 model.

## Configuration

- ST-LINK V2J46S7; Cortex-M7 r1p1; DBGMCU IDCODE `0x20036450`.
  ID `0x450` identifies the H74x/H75x family; OpenOCD probed 128 KiB flash,
  consistent with the connected H750.
- PlatformIO environment `m7_h750`, CMSIS startup, HSI 64 MHz, no PLL setup.
- GCC 12.3.1, `-Os`, `fpv5-d16`, hard-float ABI.
- FLASH_ACR `0x37`: seven flash wait states and programming delay setting 3,
  as left by CMSIS startup. This is not a tuned 64 MHz flash configuration.
- RCC_CFGR `0`; SCB_CCR `0x40200`: instruction and data caches disabled.
- Interrupts and SysTick disabled. Empty-marker overhead is recorded but not
  subtracted. Samples include marker costs and cold-start effects.

## Uninterrupted samples

| Fixture / group | Samples | Min cycles | Mean cycles | Max cycles |
| --- | ---: | ---: | ---: | ---: |
| servo before | 256 | 70,484 | 71,895.38 | 73,073 |
| servo after | 256 | 13,892 | 16,447.00 | 20,060 |
| drDRO disabled | 64 | 591 | 594.55 | 698 |
| drDRO fractional-sync | 64 | 712 | 723.61 | 772 |
| drDRO index-accelerate-cap | 64 | 786 | 790.44 | 886 |
| drDRO negative-jog | 64 | 762 | 767.11 | 826 |
| drDRO jog-stop | 64 | 748 | 764.31 | 853 |

The servo-after mean is 4.37 times faster than servo-before for these inputs.
Empty-marker measurements were 61 cycles (before), 49 (after), and 59 (drDRO).
The raw JSON files record every sample, compiler switches, ELF SHA-256, audit
logs, and register values.

## Repeat

Uploading replaces the current firmware. From the repository root:

```sh
python3 harness/device/run.py examples/servo-isr/before --env m7_h750 --output build/device/h750/before.json
python3 harness/device/run.py examples/servo-isr/after --env m7_h750 --output build/device/h750/after.json
python3 harness/device/run.py examples/drdro-isr --env m7_h750 --output build/device/h750/drdro.json
```

## Existing M7 model versus this baseline

The same GCC 12.3.1 compiler, `-Os`, hard-float settings and inputs were used
with `QB_CPU=m7 QB_WS=3 QB_DEVICE_CHECK=1`. Servo audit digests match hardware;
both drDRO runs pass the motion audits. Model series are saved as
`before-model.json`, `after-model.json` and `drdro-model.json`.

**This is a configuration-mismatched comparison**, not matched H750 validation:
the model assumes caches and its H723-oriented clock/bus ratio, while hardware
has caches disabled and seven flash wait states at 64 MHz. Cycle units avoid
a time conversion, but do not remove memory-latency and clock-ratio differences.

| Region | Hardware mean | Model mean | Model mean low–high | Point error vs hardware |
| --- | ---: | ---: | ---: | ---: |
| servo before | 71,895.4 | 36,923.8 | 28,296.2–48,670.7 | -48.64% |
| servo after | 16,447.0 | 9,050.3 | 6,497.4–12,524.0 | -44.97% |
| disabled | 594.5 | 290.2 | 257.2–398.2 | -51.18% |
| fractional-sync | 723.6 | 386.9 | 333.9–525.5 | -46.53% |
| index-accelerate-cap | 790.4 | 459.2 | 367.2–644.2 | -41.90% |
| negative-jog | 767.1 | 441.2 | 356.1–617.7 | -42.48% |
| jog-stop | 764.3 | 430.6 | 351.0–601.6 | -43.66% |

Point error is `100 * (model - hardware) / hardware`. No hardware sample falls
inside its corresponding model band: 0/256 for each servo variant, 0/64 for
each drDRO group. These are estimated instruction-cost bands, not statistical
confidence intervals. No offsets or parameters were fitted.

Before drawing conclusions about model accuracy, choose clock, flash wait
states, cache policy and memory placement explicitly. The current H723 model assumes cached
AXI SRAM; it must not be treated as a model of this cache-disabled baseline.
These workload observations are not WCET bounds or physical safety tests.
