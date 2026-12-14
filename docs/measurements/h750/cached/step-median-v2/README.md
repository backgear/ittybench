# Compare the WIP step-median M7 model with cached H750 hardware

Replay the saved QEMU PC streams with the updated model from
`/home/claude/ittybench-cyccnt`, without rebuilding fixtures or rerunning hardware.
The hardware samples are the original cached H750 runs in the parent directory:
HSI 64 MHz, seven flash wait states, instruction and data caches enabled.
Marker overhead remains included, not subtracted.

| Workload | Hardware mean cycles | Model point mean | Model mean low–high | Point error | Inputs inside band |
| --- | ---: | ---: | ---: | ---: | ---: |
| servo before | 29,773.34 | 36,075.36 | 28,073.67–56,390.43 | +21.17% | 256/256 |
| servo after | 8,038.52 | 9,420.00 | 6,829.21–14,500.71 | +17.19% | 256/256 |
| disabled | 208.80 | 286.25 | 253.25–453.25 | +37.09% | 0/64 |
| fractional-sync | 265.84 | 372.58 | 318.23–584.86 | +40.15% | 0/64 |
| index-accelerate-cap | 334.02 | 445.64 | 364.30–703.30 | +33.42% | 0/64 |
| negative-jog | 311.67 | 428.92 | 346.55–683.28 | +37.62% | 0/64 |
| jog-stop | 303.38 | 414.92 | 338.67–667.16 | +36.77% | 0/64 |

Point error is `100 * (model - hardware) / hardware`; positive means
an overestimate. The point overestimates 832/832 observed inputs.
The bands contain 512/832 inputs: both servo workloads, but none of the
drDRO inputs. No region meets the 1% mean-error target. Bands are estimated
cost ranges, not statistical confidence intervals or WCET guarantees.

The model identifies itself as `stm32h7-step-median-v2`. Its source describes
H750 single-step medians with 11 cycles subtracted for breakpoint overhead;
double-precision FP costs are measured, while single-precision costs are
extrapolated. This report checks uninterrupted workload timing, not agreement
with the single-step medians. These H750 samples are not independent-board
validation of a model developed using H750 observations, and this report
contains no H723 hardware measurements.

`provenance.json` records source commit, WIP source hashes, and input hashes.
`model.patch` preserves the cost-model changes against that commit. Original
model reports and uniform-cost experiments are unchanged. Instruction counts
were checked against the original model series for every input.

From the ittybench-device repository root, repeat each fixture with:

```sh
for fixture in before after drdro; do
    python3 /home/claude/ittybench-cyccnt/harness/count.py \
        build/device-model/h750/$fixture/benchmark.elf - \
        build/device-model/h750/$fixture/benchmark.out \
        --cpu m7 --ws 3 \
        --pc-trace build/device-model/h750/$fixture/benchmark.pcs \
        > docs/measurements/h750/cached/step-median-v2/$fixture-model.json
done
```
