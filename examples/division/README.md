# Measure divisions and check repeat scaling

Run the same source on hardware and QEMU. The first fixture, `division`, has
four indexed numerator/denominator pairs. Its marked body calls a
non-inlined `divide()` and stores a volatile result. Putting the work in a
named function gives the debugger an entry to break on and keeps the call
cost visible. Operand setup and quotient checks stay outside
the markers. Volatile operands prevent constant folding; the volatile result
prevents removal of the calculation.

Three more fixtures, `division-repeat-0`, `division-repeat-1`, and
`division-repeat-4`, each run the same four argument samples. Their names
specify how many times to divide. Operands are reloaded inside the loop so
the compiler must perform every division, not calculate one quotient and
store it repeatedly. There are 16 marked samples in total.

- [Complete C source](main.c)
- [QEMU build/run script](run.sh)
- [Hardware build configuration](platformio.ini)
- [F103 hardware runner](device.sh)
- [Repeat-scaling report](scaling.py)

## Run the model

From the repository root:

```sh
examples/division/run.sh m3
```

The script prints one table with fixture names, sample indices, division
arguments, QEMU instruction counts, modeled cycles, and cycles per instruction.
A blank line separates fixtures; the header appears only once. M3 is the
default model. Every quotient is checked outside the marked region with
`CHECK`, and plugin results must match Python replay.

The optional second argument chooses the output directory. The default is
`build/division/m3/` for this command. It contains `benchmark.elf`, `.out`,
`.json`, `.pcs`, and binary model inputs. `flamegraph.html` separates modeled
function costs from surrounding harness work. Cycles per instruction is the
region's estimated total divided by its executed instruction count, not a
hardware CYCCNT reading.

<!-- TODO: add a screenshot of flamegraph.html. -->

## Run on an F103-compatible board

**Only run this on a board you control.** The command erases/programs flash,
resets and halts the target, and may leave it in an arbitrary state on failure.
There is no automatic backup or restore. It rejects an unexpected device ID.

```sh
examples/division/device.sh build/division-f103/my-run
```

Choose an output directory that does not already exist. Each invocation keeps
its own captures and logs, including partial results if it fails.

The runner builds hardware environment `m3_f103` and a generic M3 model ELF with the same PlatformIO-installed compiler,
`-Os`, no LTO, and soft-float ABI. Hardware uses internal 8 MHz HSI, zero flash
wait states, and disabled interrupts. The model uses `--cpu m3 --ws 0`.
No external crystal is required.

[Find your debug-port ID](../../docs/device/normal.md#find-the-debug-port-id)
from the upload error. For the connected target's `0x2ba01477`, supply it
explicitly:

```sh
examples/division/device.sh build/division-f103/my-run 0x2ba01477
```

The normal F103 debug-port ID remains the default; the override does not skip
the separate device-family check. The runner collects three uninterrupted
hardware runs, saves the raw RAM dumps and decoded per-input counts, and
compares them with QEMU. It does not single-step or apply an eleven-cycle
correction.

Read `scaling.md` for the repeat sweep, `comparison/comparison.md` for raw
whole-region means, and `comparison/comparison.json` for every input/repeat.
The terminal shows one compact repeat table. `hardware/` retains the ELF,
sources, hashes, scripts, debugger logs, binary RAM dumps, JSON results, clock,
status, and audits. `model/` retains QEMU inputs and results. `build.log`,
`model-run.log`, and `comparison-run.log` retain the detailed build/model/group
summary output. The general
collector is `harness/device/normal.py`; omit `--flash` to verify and measure an
already-uploaded ELF.

### Why include zero repeats?

The loop itself and the measurement add overhead. Zero repeats measures the
loop setup/exit path and measurement overhead without doing a division.
Subtract that baseline from a nonzero total, then divide by the repeat count:

```text
added cycles per iteration = (cycles(N) - cycles(0)) / N
```

This gives the average added cost of operand loads, division, result store,
and loop control—not just the divide instruction. A zero/positive loop path
change can leave a small fixed residual, so compare both nonzero repeat counts.
Subtraction is only for this scaling check; raw captures and whole-region
hardware/model comparisons remain unchanged.

### Captured results with `divide()`

Three uninterrupted runs on a different F103 (Cortex-M3 r1p1, device ID
`0x20036410`, 128 KiB flash, debug-port ID `0x1ba01477`, 8 MHz HSI, zero wait
states) agreed exactly. The hardware columns are raw CYCCNT, with no
overhead subtracted. The model columns use `--cpu m3 --ws 0`.

| Group | Hardware mean | Model mean | Model error |
|---|---:|---:|---:|
| `division` | 30.75 | 18.00 | -41.46% |
| `division-repeat-0` | 19.00 | 6.00 | -68.42% |
| `division-repeat-1` | 42.75 | 31.00 | -27.49% |
| `division-repeat-4` | 114.00 | 106.00 | -7.02% |

For `division`, inputs 0–3 took 28, 29, 31 and 35 cycles. The same fixture with
the division inline took 23, 24, 26 and 30, so the call adds **5 cycles** on
hardware; the model adds 6. The `divide()` frame has two instructions. For
input 0 (`1 / 1`):

| Evidence | `udiv` | `bx lr` | Frame |
|---|---:|---:|---:|
| Breakpoint interval, `divide` to `divide+0x4` | 5 | | |
| Single-stepped (not normal cost) | 5 | 1 | 6 |
| Model | 6 | 3 | 9 |

The model's return costs more than the stepped one. Stepping can hide branch
refill costs, so the stepped value is not a measured return latency.

The sweep produced four intervals. The report maps only some of `main`'s
instructions between the hardware and model ELFs, because it compares register
operands and the two builds allocate registers differently. For a tiny
fixture like this one, rely on the whole-input numbers, the `divide()`
interval and the step report.

Aside from the constant overhead, these results are as intended. The whole-region
gap (28 against 18 for input 0) is mostly the marker and loop overhead that
`division-repeat-0` measures: 19 cycles on hardware against 6 in the model.
Subtract each side's own baseline and the model is close. Per added
iteration (`division-repeat-4`), hardware costs 21, 22, 24 and 28 cycles for the
four inputs and the model costs 25 for all of them. Its mean is within a cycle
or two, and slightly high, as intended. What it does not do is follow the
operand-dependent `udiv` cost; no model costs were adjusted to match.

### Captured F103-compatible results (earlier layout, inline division)

An earlier layout grouped fixtures by operand pair and tested 0, 1, 2, 4,
8, 16, 32, and 64 repetitions. Its record is retained unchanged. The current runner uses just 0, 1, and 4 to keep
its output short. Three runs of the full sweep on the connected Cortex-M3
r2p1 target produced identical results. All four zero-repeat cases took
**19 cycles**. Every measured repeat count
followed `19 + N × iteration_cost` exactly:

| Numerator / denominator | Added HW cycles / iteration | Generic M3 model |
|---|---:|---:|
| 1 / 1 | 16 | 19 |
| 255 / 3 | 17 | 19 |
| 65535 / 7 | 19 | 19 |
| 4294967295 / 3 | 23 | 19 |

For example, `1 / 1` took 19, 35, 51, 83, 147, 275, 531, and 1043 cycles.
This demonstrates linear scaling for these uninterrupted loops. It also shows
the operand-dependent hardware cost that the current generic M3 model misses;
no model costs were adjusted to match these results. To explore an
operand-dependent model, run `examples/division/run.sh m7`; it also saves
runtime division operands in `.pcs.divs`.

The target reports device ID `0x000fa410`, CPUID `0x412fc231`, and 64 KiB flash.
Call it F103-compatible rather than assuming genuine ST silicon from those
IDs alone. Raw counts and provenance are retained in
[the hardware record](../../docs/device/division-f103.json); complete captures
are under `build/division-f103/run-02/`.
