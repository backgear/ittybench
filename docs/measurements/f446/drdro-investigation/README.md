# Locate the F446 drDRO estimate excess

These snapshots compare the RAM ISR's real marked workload with the M4F model.
See [`examples/drdro-isr/MISMATCH.md`](../../../../examples/drdro-isr/MISMATCH.md)
for interpretation and rerun commands. This is F446 hardware using the F411-style
M4F model as a proxy, not F411 hardware validation.

- `reference-hardware.json`: uninterrupted 320-sample run; audits passed.
- `disabled-coarse-*.json` and `index-coarse-*.json`: ISR entry, repeated encoder
  loop header, motion dispatch, and return points.
- `disabled-div-*.json`: probes bracketing each integer divide. Register values
  show zero divided by three. Software-breakpoint step-over disturbs these short
  intervals; the six observed cycles are not a calibrated divide latency.
- `index-float0-*.json` and `index-float1-*.json`: larger FP preparation intervals
  with initial speeds zero and one. Both measure 63 cycles against 78 modeled.
- `disabled-markers/` and `index-markers/`: no internal breakpoints; control runs.
- `wrapper-disabled/`: the standalone script's automatic entry/return placement,
  verified against the uploaded ELF, with its input ELF hashes.

`*-hardware.json` includes board, selected scenario/sample, exact breakpoint
placements and any recorded scalar values. Its model partner includes cumulative
low/point/high event costs. Models start after the begin marker; hardware starts
at its entry. Read interval differences rather than treating that boundary cost
as a general correction. All ISR points use RAM software breakpoints, while the
two flash markers use hardware breakpoints.

Routine `validate.sh f446` reruns write fresh default entry/return probes to the
sibling `drdro-probes/` directory. These investigation snapshots deliberately
retain their original placements and controls rather than being overwritten by
that automated rerun.
