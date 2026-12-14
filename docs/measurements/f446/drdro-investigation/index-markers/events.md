# drDRO movable-PC probe: F446 / Cortex-M4F

Scenario `index-accelerate-cap`, input 0 (global marked sample 128).

All values are core cycles. Interval Δ is the change in HW − model since the
previous event. Hardware timestamps include the begin-marker entry overhead;
the model excludes it. Compare internal intervals, not just cumulative offsets.

| Event | Hardware | Model | HW − model | Interval Δ |
|---|---:|---:|---:|---:|
| mark_begin | 0 | 0 | +0 | +0 |
| mark_end | 573 | 614 | -41 | -41 |

SRAM points use software BKPTs; flash markers use hardware breakpoints.
Only the selected input is probed. Halts and software-breakpoint step-over can
disturb timing, especially at individual instructions. Compare against a
marker-only run (`--points`) and uninterrupted reference samples before changing
instruction costs. The verified ELF hashes and exact PCs are recorded alongside
this report. These fixtures still use fake peripherals.
