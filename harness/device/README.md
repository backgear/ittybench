# Measure the examples on a board

Run the existing example inputs and audits once, then read their cycle samples
from SRAM over ST-LINK. No UART, USB, semihosting trap, or application protocol is
needed. Uploading replaces the board's current firmware.

## One-command validation (no agent harness required)

Run this from any directory; it finds the checkout from its own path:

```sh
/path/to/ittybench-device/harness/device/validate.sh f446
# Or reconnect the L152:
/path/to/ittybench-device/harness/device/validate.sh l152
```

This is a standalone shell/Python tool, with no pi, SDK, session, or model API
dependency. It builds and flashes all three fixtures, drives GDB to read SRAM,
runs the corresponding QEMU counter model, and writes:

- `examples/servo-isr/TIMINGS.md`
- `examples/drdro-isr/TIMINGS.md`
- `docs/measurements/{l152,f446}/README.md`, raw JSON and provenance
- the generated L152 table in the root `README.md`

Other boards' records are preserved. The script checks device ID before flashing,
requires audits, checks recorded optimization/FPU flags and the configured clock,
and stages results before publishing tables. A failure exits nonzero. Uploading
replaces the board's firmware. The F446 uses the F411-style M4F model as a proxy;
that comparison is not F411 hardware validation.

Prerequisites: Python 3 (standard library only), Bash, PlatformIO, system OpenOCD,
Arm GDB/binutils, QEMU with plugin support, a host C compiler, `pkg-config`, GLib
development files and matching `qemu-plugin.h`. See the root README for the QEMU
requirements. ST-LINK must be accessible to your user. No sudo is run by the tool.
PlatformIO installs the pinned compiler/CMSIS packages if needed.

The default rerun collects model counters without drawing full flamegraphs;
normal example `run.sh` commands still perform trace replay and draw them.
The L152 rerun also repeats the CopyPlan/Append/InRange breakpoint spot checks.
Both boards probe drDRO ISR entry/return in disabled and indexing inputs and
publish matched event reports. Timing tables still use uninterrupted samples.

```sh
./harness/device/validate.sh f446 --reuse-models  # rerun hardware; reuse saved model series
./harness/device/validate.sh f446 --render-only  # regenerate Markdown; no hardware access
```

`--reuse-models` uses saved model JSON/provenance. L152 additionally requires its
matching ELF and PC trace under `build/device-model/l152/after`; both boards need
the matching drDRO ELF/PC trace under `build/device-model/BOARD/drdro`. Planner
spot-check offsets are checked against both disassemblies before use.
`--render-only` needs only Python and Bash. Fresh L152 measurements require that
board to be reconnected; regenerating its Markdown is not a new measurement.

Variable-latency point costs aim to lean slightly high, but no profile models the
load/store bus. `memcpy` and other copy loops can underestimate, even at the upper
estimate. All generated timing reports carry this policy, not a WCET claim.

Each runnable fixture is a PlatformIO project:

- `examples/servo-isr/before`
- `examples/servo-isr/after`
- `examples/drdro-isr` (its five named scenarios share one firmware image)

## L152 / Cortex-M3

Install PlatformIO, OpenOCD, `arm-none-eabi-gdb`, and GNU Arm binutils. From the
repository root:

```sh
python3 harness/device/run.py examples/servo-isr/before --output build/device/before.json
python3 harness/device/run.py examples/servo-isr/after --output build/device/after.json
python3 harness/device/run.py examples/drdro-isr --output build/device/drdro.json
```

The runner builds with PlatformIO, uploads with system OpenOCD, starts OpenOCD on port 3333,
resets the CPU, breaks at `device_done`, and dumps `bench_results`. Only one probe
and one OpenOCD session should be active. The default timeout is 120 seconds.
`reset_config none` uses software reset, so NRST need not be wired.

The `m3` environment uses the `nucleo_l152re` memory map, matching the connected
L152's 512 KiB flash / 80 KiB SRAM class; no Nucleo-specific pins are used.
It selects HSI 16 MHz × 6 / 3 = 32 MHz, voltage range 1, one flash wait state,
64-bit flash access and prefetch. Interrupts and SysTick are disabled. The ISR
fixture still uses fake peripherals and its fixed 1 ms motion interval. Its
`.RamFunc` code is copied into SRAM by the CMSIS startup.

For manual inspection:

```sh
pio run -d examples/servo-isr/after -e m3 -t upload
openocd -f interface/stlink.cfg -f target/stm32l1.cfg -c 'reset_config none'
# In another terminal:
arm-none-eabi-gdb examples/servo-isr/after/.pio/build/m3/firmware.elf
```

In GDB, use `target extended-remote :3333`, `monitor reset halt`,
`hbreak device_done`, `continue`, then `p bench_results`. Status 1 means running,
2 means success, and 3 means an audit failed; `exit_code` and `log` explain the
failure. The runner rejects failures, sample overflow, and truncated logs.
The record holds 512 samples and 1024 log bytes. DWT subtraction wraps safely
provided a single marked region takes fewer than 2³² cycles (134 s at 32 MHz).

Markers add a small cost. The runner records an empty begin/end measurement but
does not subtract it or fit an offset. The stored measurements include real
instruction fetch, dependencies and bus stalls, but not interrupt interference.
These are workload measurements, not isolated-instruction throughput tests.

## Compare with the model

Use the same compiler for QEMU and hardware. The PlatformIO projects pin GCC
12.3.1 and the ST STM32 platform; point `QB_TOOLCHAIN` at that compiler's `bin`
directory (check `arm-none-eabi-gcc --version`, since PlatformIO can keep several
versions). Run the usual M3 QEMU fixtures:

```sh
export QB_TOOLCHAIN="$HOME/.platformio/packages/toolchain-gccarmnoneeabi/bin"
QB_CPU=m3 QB_WS=1 examples/servo-isr/before/run.sh
QB_CPU=m3 QB_WS=1 examples/servo-isr/after/run.sh
QB_WS=1 examples/drdro-isr/run.sh m3
cp build/servo-isr/before/benchmark.json build/device/before-model.json
cp build/servo-isr/after/benchmark.json build/device/after-model.json
cp build/drdro-isr/m3/benchmark.json build/device/drdro-model.json
python3 harness/device/compare.py build/device --output build/device/README.md
```

The hardware ELF records its GCC switches (`-frecord-gcc-switches`), and the
runner rejects a missing `-Os`. Do not put `-Os` in `build_unflags`: PlatformIO
would remove it from our `build_flags` too, silently leaving an unoptimized build.

The comparison reports observed mean/min/max, mean model low/point/high, full
band width as a percentage of the modeled mean, mean and per-input coverage,
signed mean deviation, and a 1% mean-accuracy check. Bands are model estimates,
not confidence intervals. No tuning is applied. The checked-in first run is in
[`docs/measurements/l152`](../../docs/measurements/l152/).

## Locate a timing discrepancy with breakpoints

Upload the fixture first, then record selected entries for one input:

```sh
pio run -d examples/servo-isr/after -e m3 -t upload
python3 harness/device/trace_calls.py examples/servo-isr/after/.pio/build/m3/firmware.elf \
    --functions Plan CopyPlan MotionSqrt IntSqrtNorm --output build/device/hardware-events.json
python3 harness/count.py build/servo-isr/after/benchmark.elf - build/servo-isr/after/benchmark.out \
    --ws 1 --pc-trace build/servo-isr/after/benchmark.pcs \
    --call-events build/device/model-events.json \
    --event-symbol Plan --event-symbol CopyPlan --event-symbol MotionSqrt --event-symbol IntSqrtNorm
```

`--sample N` selects a zero-based hardware input; use `--event-sample N` for the
model. The hardware tool allows two markers and up to four selected addresses.
Flash points use hardware breakpoints; SRAM points use software BKPTs because
these cores' FPB comparators cannot cover SRAM. `--breakpoints` overrides this
choice. Both tools accept `Function+0xOFFSET` to bracket an interval
inside a function. Check both disassemblies before assuming an offset matches.
For H750 probes select `--board h750`; automatic placement uses hardware
breakpoints for AXI-SRAM PCs too, avoiding patches to cached code. Use
`--first-hit` and a single internal point per run to compare independent prefix
timestamps without repeatedly halting inside a hot loop. The
[H750 investigation](../../docs/measurements/h750/cached/investigation/) records
controls and the remaining endpoint/pipeline uncertainty.

Hardware timestamps start at marker entry; the model excludes the begin marker.
Compare event names before interpreting cycle deltas, and allow for this small
boundary difference.

CYCCNT stops during a debug halt on the tested L152. Host output time is not
counted, but halting/resuming can disturb pipeline/fetch state. Use these traces
to locate errors, then validate corrections with uninterrupted workload runs.
The [servo-after investigation](../../docs/measurements/l152/after-diagnosis.md)
records the optimization mistake and the remaining, partly canceling errors.

To iterate on just the first input, use `trim_trace.py` to keep the PC prefix
through its end marker, including all preceding fetch history. `trace_calls.py`
can select individual invocations with `--scope Append --scope-end Append+0x24c
--calls 1 7`, leaving two breakpoint slots for movable internal PCs. Both tools
accept labeled absolute addresses (`call=0x0800098e` on hardware and
`call=0x2b9e` in the model). `compare_events.py` filters the scoped calls and
rejects mismatched event sequences. See the
[Append probe recipe](../../docs/measurements/l152/append/) for complete commands
and the limits of interpreting a single-instruction debug interval.

### drDRO scenarios and SRAM PCs

`probe_drdro.sh` prepares the fixture, selects a named scenario/input, runs
matching hardware/model probes and writes `events.md` without manual sample-index
arithmetic. It verifies the uploaded ELF, records both ELF hashes, and derives
the default entry/return PCs from each disassembly:

```sh
./harness/device/probe_drdro.sh f446 --prepare --group index-accelerate-cap
./harness/device/probe_drdro.sh f446 --group index-accelerate-cap --sample 1 \
  --points entry=SynchroRefreshTimerIsr \
           motion=SynchroRefreshTimerIsr+0xa6 \
           return=SynchroRefreshTimerIsr+0x376 \
  --values 'speed=state.shared.servo.currentSpeed'
# Control run, with no internal stops:
./harness/device/probe_drdro.sh f446 --group index-accelerate-cap --points
```

Output is under `build/device/drdro-probes/BOARD/GROUP-SAMPLE/`, or `--output DIR`.
The F446 offsets above are build-specific; soft-float M3 offsets differ. Use
`--hardware-points` and `--model-points` when layouts differ but labels match.
Internal probes are disabled until the selected input begins. Earlier ignored
marker hits can still halt/resume the target. Software-breakpoint step-over can
also change timing: the disabled F446 input measured 418 cycles with markers
only, 413 with entry/return probes, and 448 with probes around every divide.
Do not turn a single-instruction debug interval into a global opcode cost.

The [drDRO mismatch report](../../examples/drdro-isr/MISMATCH.md) records those
controls and an M3 SRAM-fetch experiment. To reproduce the latter against saved
L152 samples, without connecting hardware:

```sh
./harness/device/probe_drdro.sh l152 --saved-analysis
```

It first checks that the model trace reproduces the saved baseline series. The
replay-only `--m3-sram-fetch` option then charges new SRAM instruction-fetch words
instead of flash prefetch and removes flash wait states on SRAM literals. It is
not a new default/plugin profile or a load/store-bus model. Its generated report
includes experimental upper means and per-input −10%..+1% coverage.

## Other cores

Every project has `m4f` (F411RE), `m4f_f446` (F446RE), and `m7` (H723ZG)
environments. Build with `pio run -d PROJECT -e ENV`; select the same environment
with `run.py --env`. F4 builds explicitly use `fpv4-sp-d16` hard float, HSI/PLL
100 MHz, three flash wait states, prefetch and I/D caches. The F446 has now been
hardware-tested; the F411 board has not. Recorded GCC switches prevent a silent
soft-float hardware versus hard-float model comparison.

The `m7_h750` environment uses the H750 memory map with a 128 KiB flash limit,
`fpv5-d16` hard float, CMSIS reset clocks (HSI 64 MHz), and both caches enabled.
Run each fixture with `run.py --env m7_h750`; the first hardware baseline is in
[`docs/measurements/h750`](../../docs/measurements/h750/). The runner reads H7
ID/flash/clock registers at their H7 addresses and records SCB_CCR cache bits.
The H750 ID check identifies the H74x/H75x family, not the exact part number.

The H723 `m7` environment remains a staging configuration: `fpv5-d16` hard
float, CMSIS reset clocks, both caches enabled, no hardware validation.
Choose clock, flash wait states, cache policy and memory placement before model
comparison. An M7 CPU alone does not make timing comparable to the H723
cached-AXI-SRAM profile.
