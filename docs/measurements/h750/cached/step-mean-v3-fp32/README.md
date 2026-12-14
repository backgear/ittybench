# Compare the FP32-updated M7 model with cached H750 hardware

Replay the saved QEMU traces using `ittybench-cyccnt` commit `604cc70`
(full commit and source/input hashes in `provenance.json`). The model still
reports `stm32h7-step-mean-v3`, with 1/16-cycle costs and a 2% class-cost margin.
It now includes measured H723 FP32 means from repeated drDRO and Bezier traces;
unmeasured FP32 classes retain a fallback. This is not the same source revision
as the earlier Q4 report, despite the unchanged model name.

No hardware was rerun. These are the original cached H750 samples: HSI 64 MHz,
seven flash wait states, both caches enabled, marker overhead not subtracted.
Instruction counts match the preceding model series on every input.

| Workload | Hardware mean cycles | Model point mean | Model mean low–high | Point error | Inputs inside band |
| --- | ---: | ---: | ---: | ---: | ---: |
| servo before | 29,773.34 | 38,053.68 | 28,481.57–56,478.27 | +27.81% | 256/256 |
| servo after | 8,038.52 | 9,794.32 | 6,876.57–14,553.60 | +21.84% | 256/256 |
| disabled | 208.80 | 306.38 | 253.25–456.81 | +46.73% | 0/64 |
| fractional-sync | 265.84 | 387.28 | 298.23–589.13 | +45.68% | 0/64 |
| index-accelerate-cap | 334.02 | 458.66 | 335.05–707.79 | +37.32% | 42/64 |
| negative-jog | 311.67 | 443.02 | 325.30–687.60 | +42.14% | 0/64 |
| jog-stop | 303.38 | 431.44 | 320.17–671.21 | +42.21% | 1/64 |

Point error is `100 * (model - hardware) / hardware`. The point overestimates
832/832 observed inputs; the bands contain 555/832. No region meets
the 1% mean-error target. Estimated cost bands are not confidence intervals or
WCET bounds, and overestimation on this dataset is not a general guarantee.

The servo results and disabled drDRO result are unchanged. The FP32 drDRO paths
change modestly; changing only FP32 costs does not remove the previously
observed integer-loop mismatch. This is an uninterrupted H750 workload check
of a model partly fitted to H723 single-step observations, not a new H723
hardware measurement or an independent-workload validation of drDRO.

Earlier reports are preserved. To repeat from the ittybench-device root:

```sh
for fixture in before after drdro; do
    python3 /home/claude/ittybench-cyccnt/harness/count.py \
        build/device-model/h750/$fixture/benchmark.elf - \
        build/device-model/h750/$fixture/benchmark.out \
        --cpu m7 --ws 3 \
        --pc-trace build/device-model/h750/$fixture/benchmark.pcs \
        > docs/measurements/h750/cached/step-mean-v3-fp32/$fixture-model.json
done
```
