# Source origin

ittybench was extracted from `analog-servo-review-motion`, starting from a
working checkout at Git revision `e9e895a581e380ca699a2e0273368f09d4da17ea`.
That checkout contained uncommitted harness and flamegraph changes; the
revision alone does not identify every copied byte. `origin-files.json`
records SHA-256 hashes of the files at extraction, before local adaptation.

The source repository is MIT licensed, copyright 2026 backgear. Its license
and copyright notice are retained in `LICENSE` and apply to the copied
harness and example code.

## Mapping

- `tools/qemu_bench/` → `harness/`, excluding the project-specific motion runner
  and its documentation. `env.sh` was adapted to remove firmware paths and
  PlatformIO defaults; runner/report wording was made project-independent.
- `tools/test_qemu_bench.py` → `tests/test_harness.py`.
- `tools/test_qemu_flamegraph.py` → `tests/test_flamegraph.py`.
- `firmware/test/support/MotionBaseline.c` →
  `examples/servo-isr/before/src/MotionBaseline.c`, unchanged.
- `firmware/src/{MotionReference,MotionRoots,IntSqrt}.c` →
  `examples/servo-isr/after/src/`, unchanged.
- `firmware/test/support/MotionBenchCases.h` and the required firmware headers
  → `examples/servo-isr/common/`, unchanged.

The frozen baseline identifies its own upstream oracle revision as `39be653`.
Both example drivers are new, use the copied shared workload definitions,
and select only `random-short-retarget`. They are diagnostic subsets, not the
original complete 19-case hardware-comparison benchmark.

No compiler, QEMU binary, C library, or third-party toolchain source is copied
into this repository. Linked build outputs may contain externally licensed
runtime/library code; they are ignored rather than distributed here.
