# ittybench

ittybench shows where bare-metal code spends its instructions and modeled
cycles. It runs marked regions under QEMU, counts their executed instructions,
and produces cycle estimates and interactive instruction-level flamegraphs.

## Supported targets

* **Cortex-M3**, using QEMU's `mps2-an385` machine (soft float, models for F103
  and L152 flash latency)
* **Cortex-M4F**, using QEMU's `mps2-an386` machine (hard float, model for F411)
* **Cortex-M7** (also `mps2-an386`, but I haven't compared with hardware yet)

This is not a general CPU timing simulator or an STM32 peripheral emulator.
The trace records execution; a separate model assigns costs. See
[`harness/TIMING.md`](harness/TIMING.md) for assumptions and limitations.

## Run the before/after examples

The [`servo-isr` example](examples/servo-isr/) plans the same 256 deterministic
`random-short-retarget` inputs with two solvers:

- [`before/`](examples/servo-isr/before/): frozen double-precision planner with
  unconditional 48-step bisection.
- [`after/`](examples/servo-isr/after/): optimized planner with Newton/root helpers.

Both run untimed finite-value, continuity, and jerk audits. Only the call to
prepare a trajectory is counted, and the goal isn't to _test_ this so much as
_bench_ it.  You should still have tests :)

You need:

- Bash and Python 3.8+ (Python code uses only the standard library).
- `arm-none-eabi-gcc`, `arm-none-eabi-nm`, and `arm-none-eabi-objdump`, with
  newlib including `nano.specs`.
- `qemu-system-arm` with `mps2-an385`, plugins, and
  `-accel tcg,one-insn-per-tb=on` support.
- A host C compiler, `pkg-config`, GLib development headers, and
  `qemu-plugin.h` matching the installed QEMU plugin API.

Put the Arm GNU toolchain on `PATH`, or point `QB_TOOLCHAIN` at its `bin`
directory. No PlatformIO installation or parent checkout is required. The
extracted examples were checked with GCC Arm 7.2.1, `-Os`, no LTO; compiler
versions change generated code and counts (but should not affect our ability to
extract stacks -- we don't need frame pointers).

```sh
# Optional if the toolchain is already on PATH:
export QB_TOOLCHAIN=/path/to/toolchain/bin

./examples/servo-isr/before/run.sh
./examples/servo-isr/after/run.sh
python3 examples/servo-isr/compare.py

# Open these with a browser:
# build/servo-isr/before/flamegraph.html
# build/servo-isr/after/flamegraph.html
```

Each run writes an ELF, semihost output, counters, PC trace, JSON summary,
source-hash manifest, Markdown report, and self-contained HTML. Trace replay
must reproduce the plugin's JSON exactly before the runner succeeds. The
before example takes longer because it executes the unoptimized solver.
PC traces can consume hundreds of megabytes; delete `build/` to remove outputs.
Pass an output directory to either example's `run.sh` to keep another run.

There is a timeout set by `QB_TIMEOUT` that defaults to 900 seconds.

## Run the drDRO ISR on three cores

The self-contained [`drdro-isr` example](examples/drdro-isr/) exercises the real
drDRO motion ISR with deterministic fake encoder inputs and motion assertions.
No firmware checkout or PlatformIO build is required.

```sh
./examples/drdro-isr/run.sh             # M3, F411/M4F, and H723/M7
# Open build/drdro-isr/{m3,m4f,m7}/flamegraph.html
```

It includes a frozen firmware snapshot; set `DRDRO_ROOT` to test a live checkout.
See its README for the measured scenarios, output paths, and timing limitations.

## Read a flamegraph

Widths show summed modeled point-estimate cycles. Click a frame to zoom,
Reset to return, or search for a function, opcode, or address. Horizontal
position is not time order. Instruction leaves partition a function's self
cost; a function's width includes its descendants.

Hover details show calls and cycles per call, instruction executions and
cycles per execution, or samples at group level. Calls are reconstructed
from instruction flow; symbol-crossing jumps are treated as tail calls.
Counts are per displayed call path. Exception/interrupt unwinding, threads,
and arbitrary nonlocal stack transfers are not supported.

## Benchmark your own code

Build a bare-metal ELF with `harness/start.c` and `harness/link.ld`, or use
`harness/env.sh` from Bash. The fixture defaults to a single Cortex-M3
vCPU and the `mps2-an385` memory layout. Set `QB_CPU=m4f` for Cortex-M4F
hard-float compilation and QEMU's `mps2-an386`; startup enables the FPU.
`QB_CPU=m7` selects Cortex-M7, `fpv5-d16` hard float, and QEMU's `mps2-an500`.
Use the same `QB_CPU` when building and running. For example:

```sh
export QB_CPU=m4f
source harness/env.sh
qb_link /tmp/example-m4f.elf harness/example.c
harness/run_fast.sh /tmp/example-m4f.elf /tmp/example-m4f
```

M4F runs use explicit FPU costs, ART-like instruction/literal caches, and SRAM
fetch penalties. M7 runs use serialized FP costs and 32 KiB instruction/data
cache estimates, without dual-issue modeling. These are rough estimates, not
calibrated models. The M7 profile interprets QEMU SRAM code as a cached AXI-SRAM
proxy, **not** as H723 DTCM despite the fixture's `0x20000000` address.
`QB_CPU=m3` selects Cortex-M3 with software floating point.

```sh
source harness/env.sh
qb_link /tmp/example.elf harness/example.c
harness/run_fast.sh /tmp/example.elf /tmp/example
```

A benchmark defines non-inlined `mark_begin()` and `mark_end()` functions
with compiler memory barriers. Each call pair delimits one measured region.
Before each group, print `NAME COUNT\n` through `semi_puts()`. Group names must
be unique, contain no whitespace, and appear in region order. Prefix audit
or diagnostic lines with `#`. Return nonzero from `main()` on audit failure.
See [`harness/example.c`](harness/example.c).

The fast runner aggregates costs in a QEMU plugin rather than writing one
text line per instruction. To retain a compact PC trace and draw a flamegraph:

```sh
QB_PC_TRACE=/tmp/example.pcs harness/run_fast.sh /tmp/example.elf /tmp/example
python3 harness/count.py /tmp/example.elf - /tmp/example.out --ws 2 \
  --pc-trace /tmp/example.pcs --flamegraph /tmp/example.html > /tmp/replayed.json
cmp /tmp/example.json /tmp/replayed.json
```

Use the **same CPU profile and wait-state setting** for collection and replay.
For example, add `--cpu m4f --ws 3` or `--cpu m7 --ws 3` to `count.py` when
replaying the corresponding profile. `count.py`
needs the toolchain on `PATH` when invoked directly. The text runner,
`harness/run.sh ELF PREFIX`, remains useful for checking the plugin; set
`KEEP_LOG=1` to retain its much larger log.

## Replay performance

Replay predecodes instruction metadata and cost tables once, accumulates
instruction self costs in one call tree per explicitly counted group, and
memoizes finalized inclusive totals. The saved servo-planner trace measured
**240.42 s before → 69.83 s after** these changes, with exactly matching JSON
and flamegraph trees. See [the measurement record](docs/replay-performance.md)
for the command, machine, memory use, and retained baseline artifacts.

## What the cycle model does not promise

QEMU does not supply hardware instruction timings. Each model assigns an
instruction cost range and a point estimate, accounting for observed branch
flow, preceding load/store instructions, IT blocks, and modeled flash fetches.
The M3 profile assumes 64-bit flash lines and a two-line prefetch buffer;
the F411 and H723 cache assumptions are documented in `harness/TIMING.md`. Costs are not
calibrated guarantees or WCET bounds; division operands, bus contention,
interrupts, and many memory-system effects are not captured.

Anecdotally, the estimation quality on the F103 for math-heavy examples (like
the two above) is quite good, about 1%.

The main thing to watch out for is that unknown instruction mnemonics currently
receive a generic fallback cost.  F411 and H723 profiles give known FP
operations explicit costs, but do not model dependencies, overlap, or the
complete instruction set. Their cache and memory rules are simplified
approximations and just spot-checked.  There are probably omissions.

`harness/selfcheck.c` provides divide and flash-line probes. The QEMU path is
covered by tests. Its optional hardware DWT path has not been rerun as part
of this extraction. Calibrate against a physical board before using absolute
cycle estimates to make real-time decisions.

## Tests and layout

```sh
uvx pytest
```

Integration tests skip when optional QEMU/toolchain dependencies are absent.
They compare text tracing, plugin collection, and trace replay across CPU
profiles and wait-state settings. Unit tests cover FP costs, cache conflicts,
line crossings, SRAM fetch penalties, flamegraph calls, and tail-call returns.

- `harness/`: collection, the current target/runtime fixture, timing model,
  reports, and visualization. Collection and timing are still partly coupled
  in `count.py`; extracting this tree is not a completed backend redesign.
- `examples/`: two standalone solver snapshots and shared inputs/audits.
- `tests/`: harness checks independent of the original firmware repository.
- [`ORIGIN.md`](ORIGIN.md): source provenance and retained license notice.

## License

MIT; see [`LICENSE`](LICENSE). QEMU, the compiler, newlib, and other external
build/runtime dependencies retain their own licenses and are not vendored.
