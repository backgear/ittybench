# drDRO: saved L152 SRAM-fetch experiment

This replays the recorded M3 instruction stream against saved hardware samples.
It does not connect to or remeasure a board. Default model costs are unchanged.

| Region | Actual mean | Default estimate | SRAM-fetch estimate | Experimental upper mean | Actual vs experiment | Samples in −10%..+1% |
|---|---:|---:|---:|---:|---:|---:|
| disabled | 405.00 | 305.00 | 426.00 | 529.00 | -4.93% | 64/64 |
| fractional-sync | 885.22 | 802.92 | 935.89 | 1,081.55 | -5.41% | 64/64 |
| index-accelerate-cap | 1,702.05 | 1,654.25 | 1,796.22 | 2,015.53 | -5.24% | 64/64 |
| negative-jog | 1,473.55 | 1,413.08 | 1,552.69 | 1,756.56 | -5.10% | 64/64 |
| jog-stop | 1,356.81 | 1,285.91 | 1,424.89 | 1,618.95 | -4.78% | 64/64 |

The experiment uses the existing M4F-style charge of one cycle per new SRAM
instruction-fetch word, including straddling Thumb instructions. It stops applying
flash prefetch and flash literal wait states to SRAM addresses. Flash code retains
the M3 flash model. There is no fitted scale factor or per-scenario correction.

This is a replay-only candidate, not a new default/plugin model or a load/store-bus
simulation. New L152 movable-PC measurements are still needed to check the local
fetch/stall explanation. A conservative fit to these saved inputs is not a WCET bound.
