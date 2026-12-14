# Compare Q4 M7 class-mean costs with cached H750 hardware

Replay the same saved QEMU traces using `ittybench-cyccnt` commit `6917bc2`
(full commit and source/input hashes in `provenance.json`). The model reports
`stm32h7-step-mean-v3`: class means with a 2% margin, rounded to 1/16 cycle.
Python replay emits cycles, not raw fixed-point units; no additional division
by 16 is needed for these tables.

No hardware was rerun. These are the original cached H750 samples: HSI 64 MHz,
seven flash wait states, both caches enabled, marker overhead not subtracted.
Instruction counts match the earlier model series on every input.

| Workload | Hardware mean cycles | Model point mean | Model mean low–high | Point error | Inputs inside band |
| --- | ---: | ---: | ---: | ---: | ---: |
| servo before | 29,773.34 | 38,053.68 | 28,481.57–56,478.27 | +27.81% | 256/256 |
| servo after | 8,038.52 | 9,794.32 | 6,876.57–14,553.60 | +21.84% | 256/256 |
| disabled | 208.80 | 306.38 | 253.25–456.81 | +46.73% | 0/64 |
| fractional-sync | 265.84 | 396.47 | 318.23–589.13 | +49.14% | 0/64 |
| index-accelerate-cap | 334.02 | 474.72 | 364.30–707.79 | +42.13% | 0/64 |
| negative-jog | 311.67 | 461.26 | 346.55–687.60 | +47.99% | 0/64 |
| jog-stop | 303.38 | 447.79 | 338.67–671.21 | +47.60% | 0/64 |

Point error is `100 * (model - hardware) / hardware`. The point overestimates
832/832 observed inputs; the estimated bands contain 512/832.
No region meets the 1% mean-error target. Relative to the previous step-median
v2 comparison, all seven mean errors increase on this saved dataset. Agreement
with single-step measurements need not imply agreement with uninterrupted
workloads. The explicit 2% class-cost margin is not a guarantee of 2% error
for a workload. Single-precision FP costs remain extrapolated.

This report contains no new H723 observations and is not independent-board
validation. These bands are estimated cost ranges, not confidence intervals or
WCET bounds. Earlier reports are preserved.

To repeat from the ittybench-device repository root:

```sh
for fixture in before after drdro; do
    python3 /home/claude/ittybench-cyccnt/harness/count.py \
        build/device-model/h750/$fixture/benchmark.elf - \
        build/device-model/h750/$fixture/benchmark.out \
        --cpu m7 --ws 3 \
        --pc-trace build/device-model/h750/$fixture/benchmark.pcs \
        > docs/measurements/h750/cached/step-mean-v3-q4/$fixture-model.json
done
```
