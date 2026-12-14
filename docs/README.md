# Understand and check cycle estimates

Start with the [cycle-model comparison](cycle_model_comparison.md) for hardware
issue width, floating-point support, profile selection, and shared timing
limits. Hardware capability and the timing model's schedule are different.
See [using estimates for ISR budgets](using_estimates.md) for relative
comparisons, the goal of slightly high estimates, and hardware checks.

## Core profiles

- [M3 / L152](m3.md): single issue, software FP32/FP64, SRAM-fetch and
  software-helper discrepancies.
- [M4F / F446 and L431](m4.md): single issue, hard-float FP32, software FP64,
  F411-style fetch proxy and FP scheduling discrepancies.
- [M7 / H750 and H723](m7.md): hardware dual issue and hard-float FP32/FP64,
  but an additive model without dual-issue scheduling.
- [M3/M4 validation records](m3-m4-validation.json): means, sample counts,
  input hashes, and exact error definitions.

## Hardware collection

Start with the [collection overview](device/README.md): broad measurements,
localization, stepping, CYCCNT transfer/storage, board gotchas, and offline
comparison commands. Run commands from the repository root. Collectors and
report generators stay under `harness/device/`.

- [Deterministic breakpoint sweeps](device/sweep.md): fixed schedules,
  same-reset intervals, controls, and resumable captures.
- [Sweep reports](device/sweep_report.md): verified disassembly alignment and
  independent interval comparisons.
- [Single stepping and histograms](device/step.md): raw transitions,
  explicit overhead assumptions, and model comparison.
- [H723 calibration suite](device/capture_suite.md): uninterrupted runs,
  marker controls, and step captures with archived provenance.
- [Transplanted L431 setup](device/l431.md): clock sources, memory limits,
  and the provisional M4F model.

## Replay implementation

[How collection and replay stay fast](replay-performance.md) explains
plugin-side aggregation, compact traces, predecoded metadata, and flamegraph
bookkeeping. Faster replay does not improve timing accuracy.

Example READMEs stay beside their fixtures; executable code, HTML source
templates, and generated measurement reports are not moved into this index.

## Serve this documentation

From the repository root:

```sh
python3 -m venv build/mkdocs-venv
build/mkdocs-venv/bin/python -m pip install -r requirements-docs.txt
build/mkdocs-venv/bin/mkdocs serve
```

Open `http://127.0.0.1:8010/`. The server rebuilds when documentation or linked
model sources change. Use `mkdocs build --strict` with the same environment
for a checked static build in `build/site/`. The site publishes only the
explicitly linked source files, not arbitrary worktree files or captures.
