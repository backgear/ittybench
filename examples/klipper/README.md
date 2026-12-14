# Exercise Klipper's motion pipeline on Arm

Run Klipper's look-ahead planner, generate compressed step commands, and replay
those commands through its MCU scheduler and stepper code. The fixture checks
that the commands produce the expected positions and pulse times before counting
the MCU dispatch loop.

Klipper does **not** plan trajectories on a Cortex-M3. Python on the printer host
plans moves; host C helpers generate and compress steps; the MCU schedules GPIO
edges. This example keeps that boundary visible. The host helpers are also
cross-compiled to Arm as a **porting experiment**, not as a model of their native
Linux-host performance. Python planning runs on the build machine, outside QEMU
and all cycle-counted regions.

## Run

Use the toolchain and QEMU dependencies listed in the repository README. Python
uses only the standard library; it does not need Klipper's CFFI module, printer
configuration, serial connection, or a running Klippy process.

```sh
KLIPPER_ROOT=~/klipper ./examples/klipper/run.sh       # M3 and M7
./examples/klipper/run.sh m3                         # only M3
./examples/klipper/run.sh m7 /tmp/klipper-m7          # custom output directory
```

`KLIPPER_ROOT` defaults to `~/klipper`. The checkout is read directly and is never
modified. There is no frozen firmware copy and no source patch. The small board
shim lives in `include/board/`; generic IRQ, I/O, and program-memory headers come
from the checkout. Unsupported upstream API changes fail the build or audits
rather than silently falling back to a replacement algorithm. Klipper's source
is GPLv3; generated executables include that code and remain subject to its
license.

Outputs live under `build/klipper/{m3,m7}/`:

- `planner.json`, `planned.h`: actual Python look-ahead output.
- `streams.h`: decoded compressed commands plus an independently expanded integer
  timestamp and position oracle for the MCU.
- `source.json`: checkout path, Git commit, hashes of source files and the fixture.
- `compiler.txt`: compiler version and flags.
- `{host,full,both-edge}/`: ELF, map, disassembly, symbols, semihost output,
  counts, `report.md`, `timings.json`, and interactive `flamegraph.html`.
- `build/klipper/compare.md`: whole-path cycle estimates for both cores.

Collection and PC-trace replay must produce identical JSON. PC traces and M7
operand sidecars are deleted after verification; set `KEEP_TRACE=1` to retain
them. `QB_WS`, `QB_TIMEOUT`, `QB_TOOLCHAIN`, `QB_CC`, and `QB_QEMU` work as in the
other examples. `run.sh` selects `QB_CPU` from its argument.

## Workloads and checks

All paths start at the origin, use 80 steps/mm, request 40 mm/s, and limit
acceleration to 1000 mm/s². Junction deviation corresponds to a 5 mm/s square
corner velocity; minimum cruise ratio is 0.5 for the square and serpentine,
and zero for the short XYZ path so it exercises triangular profiles.

| Path | Purpose |
|---|---|
| 4 mm square | Cruise segments, right-angle junctions, axis changes and reversals |
| Eight-pass serpentine | Diagonal Cartesian motion, repeated reversals, long step queues |
| Twelve short XYZ moves | Triangular profiles, simultaneous three-axis stepping, short reversals |

`prepare.py` loads the unchanged `Move` and `LookAheadQueue` definitions from
`klippy/toolhead.py` using Python's AST. It omits printer imports and `ToolHead`
construction. A minimal settings object supplies motion limits; there are no
extruder or extra-axis junction constraints. It queues each whole path and does a
non-lazy flush. Audits check finite, nonnegative phase durations, distance
integration, junction velocity continuity, and rest at both ends.

The `host` ELF compiles unchanged `trapq.c`, `itersolve.c`, `kin_cartesian.c`,
`stepcompress.c`, and `msgblock.c`. It measures three regions per path:

1. Append the planned trapezoids and update queue sentinels.
2. Generate Cartesian XYZ steps. This includes compression when the helper
   flushes on direction changes or queue growth; it is not a solver-only count.
3. Flush the remaining compressed steps and encode their messages.

Allocation and message encoding are real newlib/upstream operations, not stubs.
The fixture replaces `errorf()` with a fatal semihost diagnostic; a normal run
never calls it. Untimed audits check step-history totals, signed final positions,
and the solver's final commanded coordinates. Upstream's own `check_line()`
checks compressed timestamps against its error bound (36 ticks at 72 MHz).
The actual encoded VLQ payloads are decoded after measurement, then expanded by
`streams.py` using integer arithmetic. No hand-written replacement compressor
or planner supplies the MCU input.

The `full` and `both-edge` ELFs include unchanged `src/stepper.c` and `src/sched.c`.
Both enable `CONFIG_INLINE_STEPPER_HACK`. The first schedules separate step and
unstep events with a 144-tick (2 µs) pulse. The second enables the optimized
both-edge path with zero pulse delay. All axes are configured and all commands
queued before measurement, with the same 72 MHz motion clock and initial step
clock as the host compressor.

Each MCU path runs twice. The first, untimed run checks **every** active edge's
timestamp and mid-move position against the expanded command stream; traditional
unsteps must occur exactly 144 ticks later. It also checks final positions, idle
step levels for traditional drivers, empty queues, and return of every move node
to the free list. The second measures only dispatch: virtual-time advancement,
the real timer-list scheduler, and the real stepper callbacks. The scheduler's
periodic timer also runs. Configuration, queueing, printing, and audit comparisons
are outside the marked region.

## Compiler choices

The runner follows the relevant flags in the live checkout's `Makefile`,
`src/stm32/Makefile`, and `klippy/chelper/__init__.py`:

- Both pipelines use `-O2`, LTO, `-fwhole-program`, and
  `-fno-use-linker-plugin`.
- MCU code uses GNU C11, function/data sections, no deletion of null-pointer
  checks, and `-flto=auto -ggdb3`. This models a 64 KiB-or-larger STM32F103
  configuration; Klipper selects `-Os` for some smaller-flash targets instead.
- Host C helpers retain `-fPIC`. Shared-library linking and x86 SSE flags are
  omitted because this is a bare-metal Arm executable.
- M3 uses `-mcpu=cortex-m3 -mthumb -mfloat-abi=soft`; M7 uses
  `-mcpu=cortex-m7 -mthumb -mfloat-abi=soft`. Klipper's STM32 Makefile does not
  enable an FPU ABI. Unlike some other examples, M7 therefore uses **software
  floating point**, including for the host helpers' double arithmetic.
- Startup is outside whole-program LTO so the vector-table entry remains live.
  Harness linking uses newlib nano/nosys and the QEMU memory layout, not a
  Klipper firmware linker script.

The both-edge configuration is supported by Klipper's STM32F1/F7 configurations;
Klipper does not advertise this optimization for STM32H7. The M7 both-edge run is
an architecture experiment, **not** a claim that stock H7 firmware enables it.
Flags are transcribed here, not automatically regenerated by Kconfig. Inspect
`compiler.txt` when comparing compiler versions or upstream changes. Current Arm
newlib typedefs can trigger format warnings in unchanged host helper error
messages; these messages are never executed on a passing run.

## Limits

The board shim maps STM32-style GPIO output registers to SRAM and advances the
clock directly to each timer event. IRQ save/restore uses Klipper's actual
Cortex-M assembly, but dispatch is synchronous: there is no exception entry,
interrupt preemption, APB traffic, DMA, or physical pulse jitter. OID allocation
and move-node storage are fixture implementations, not firmware configuration
commands. All commands fit in a fixed 2048-node pool; this does not measure serial
streaming or queue starvation. A shutdown request fails the benchmark immediately.

The fixture tests Cartesian motion only. It does not cover lazy look-ahead
flushes, G-code parsing, delta/CoreXY kinematics, input shaping, pressure advance,
extrusion, homing/trsync, emergency-stop recovery, or a complete Klippy process.

M3 defaults to one modeled flash wait state; M7 defaults to three and uses the
harness's approximate H723 cache/cost profile. Reports use 72 MHz and 216 MHz
respectively only to convert modeled cycles to time. SRAM GPIO and synthetic
time hide real peripheral and scheduling costs. Do not read these reports as
maximum safe step rates or calibrated STM32F103/F7/H7 latency measurements.

Run the fixture's native regression tests with:

```sh
python3 -m unittest discover -s tests -p test_klipper.py -v
```

The stream-expansion test needs no checkout. The planner/helper integration test
uses `KLIPPER_ROOT` (or `~/klipper`) and host `gcc`; it skips if they are absent.
The Arm runner separately performs the timestamp audits and trace checks on both
cores.
