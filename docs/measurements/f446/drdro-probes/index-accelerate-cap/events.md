# drDRO movable-PC probe: F446 / Cortex-M4F

Scenario `index-accelerate-cap`, input 0 (global marked sample 128).

All values are core cycles. Interval Δ is the change in HW − model since the
previous event. Hardware timestamps include the begin-marker entry overhead;
the model excludes it. Compare internal intervals, not just cumulative offsets.

| Event | Hardware | Model | HW − model | Interval Δ |
|---|---:|---:|---:|---:|
| mark_begin | 0 | 0 | +0 | +0 |
| entry | 28 | 7 | +21 | +21 |
| return | 550 | 595 | -45 | -66 |
| mark_end | 568 | 614 | -46 | -1 |

SRAM points use software BKPTs; flash markers use hardware breakpoints.
Internal points are enabled only for the selected input. Earlier begin-marker
hits are ignored by GDB but may still halt/resume the core. Halts and step-over can
disturb timing, especially at individual instructions. Compare against a
marker-only run (`--points`) and uninterrupted reference samples before changing
instruction costs. The verified ELF hashes and exact PCs are recorded alongside
this report. These fixtures still use fake peripherals.
