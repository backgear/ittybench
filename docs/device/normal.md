# Record start-to-end cycles for each fixture input

## Hardware records CYCCNT in RAM

The board runs the same `main()` shown in the [overview](README.md), including its samples and
`CHECK` calls. The harness enables the DWT cycle counter at `0xe0001004`.
`device_begin` reads it; `device_end` saves the elapsed cycles in
`bench_results.cycles[]` without halting inside the marked body.

There is no serial output. The runtime reserves `bench_results` in RAM for
the timing deltas, fixture names, audit text, clock, count, and completion
status. GDB connects through OpenOCD and ST-LINK/SWD, stops at `device_done`,
and dumps that block to a binary file. The collector decodes it into JSON.
No SWO, serial connection, or additional serial-output parser is needed, and
reading back the results does not add to their recorded cycle counts.

## QEMU records instructions and models cycles

QEMU's plugin observes executed instructions and applies cost tables plus
modeled fetch/cache state. It does not measure hardware CYCCNT. The plugin
writes aggregates to `.regions` and the executed PC trace to `.pcs`.
Semihosting sends fixture names and audit text to `.out`; Python reads the
results and writes `.json`. `count.py` can replay the same trace with another
model revision. Instruction count and cycle count measure different things
and should not be confused.

## Run the example

Run the example on an F103-compatible board:

```sh
examples/division/device.sh build/captures/f103-division
```

**Only run this on a board you control.** It will flash the board once for
this **example**, regardless of the number of fixtures or samples it contains.
The rest is done with a debugger. This command builds the hardware and QEMU ELFs,
checks the device ID, uploads the hardware ELF, and collects three complete
runs using debugger resets. There is no automatic backup or restore, and a
failure may leave the board in an arbitrary state.

Choose an output directory that does not already exist. Each invocation keeps
its own captures and logs, including partial results if it fails.

Only one collector may own ST-LINK and GDB port 3333.

## Find the debug-port ID

On the F103 clone used here, the upload fails with this error in
`hardware/openocd.log`:

```text
Warn : UNEXPECTED idcode: 0x2ba01477
Error: expected 1 of 1: 0x1ba01477
```

That unexpected number, `0x2ba01477`, is your debug-port ID. The failed run
has already created its output directory and saved its logs there. Run again
with the ID as the second argument and a different directory name. Here we
add `-retry` to the original name:

```sh
examples/division/device.sh build/captures/f103-division-retry 0x2ba01477
```

For this retry, replace `build/captures/f103-division` with
`build/captures/f103-division-retry` in the commands below. If the first upload
succeeded, its results are in the original directory and no retry is needed.

## Compare the saved results

The runner already writes `comparison/comparison.md` for fixture stats,
`comparison/comparison.json` for every sample, and `scaling.md` for the
overhead example linked from the overview. To regenerate the comparison offline without
flashing or running the board again:

```sh
python3 harness/device/compare_normal.py \
    --normal build/captures/f103-division/hardware/normal-0*.json \
    --model build/captures/f103-division/model/benchmark.json \
    --output build/reports/f103-division-normal
```

Each sample contributes once, using its median hardware value across repeats.
Positive percentage error means the model is high relative to hardware.
These are the raw cycle counts, with no adjustments yet. The tool checks
that both runs cover the same fixtures and samples and that the hardware
clock is consistent. The runner only reaches this comparison after all
`CHECK`s succeed.

## Example: run it, read it

Run the division example on the F103 (see the warnings above: it flashes the board):

```sh
examples/division/device.sh build/captures/f103-division-fn
```

`comparison/comparison.md` holds the raw whole-input result, with no
adjustment. These are the captured values for the `divide()` build, the
M3 model at zero wait states against the board:

```text
| Group | Inputs | Hardware mean | Model mean | Model error |
|---|---:|---:|---:|---:|
| division | 4 | 30.75 | 18.00 | -41.46% |
| division-repeat-0 | 4 | 19.00 | 6.00 | -68.42% |
| division-repeat-1 | 4 | 42.75 | 31.00 | -27.49% |
| division-repeat-4 | 4 | 114.00 | 106.00 | -7.02% |
```

`scaling.md` subtracts each fixture's zero-repeat result:

```text
| division-repeat-4 | 0 | 1 / 1          | 44 | 103 | 106.000 | 21.000 |
|                   | 1 | 255 / 3        | 44 | 107 | 106.000 | 22.000 |
|                   | 2 | 65535 / 7      | 44 | 115 | 106.000 | 24.000 |
|                   | 3 | 4294967295 / 3 | 44 | 131 | 106.000 | 28.000 |
```

How to read this:

1. **Positive error means the model is high.** Here it is negative: the model
   is low for every group.
2. **The big gap is constant.** `division-repeat-0` runs no division. Hardware
   takes 19 cycles and the model 6, so about 13 cycles are marker and loop
   overhead that the model does not charge. That constant also explains why
   the error shrinks as repeats grow: -68%, -27%, -7%.
3. **Compare after removing each side's own baseline.** Per added iteration the
   hardware costs 21, 22, 24 and 28 cycles for the four inputs and the model
   costs 25 for all of them. The model's mean is slightly high, as intended;
   it does not follow the operand-dependent `udiv`.
4. **Do not subtract the overhead from the raw capture.** The baseline is for
   this scaling check only. Raw results stay unchanged.
5. **Localize before explaining.** Whole-input numbers say how big the miss is,
   not where it is. Use [the sweep](sweep.md) to find the function, then
   [stepping](step.md) to form a hypothesis.

## Where the files go

You choose the output directory; `build/` is the convention, not a hidden cache.
For `device.sh build/captures/f103-division-fn`:

| Path | Contents |
|---|---|
| `hardware/` | `firmware.elf`, `source/`, `plan.json`, `disassembly.txt`, `normal-NNN.bin`/`.json` per repeat, `normal.json`, identity and flash logs, GDB/OpenOCD logs |
| `model/` | `benchmark.elf`, `.out`, `.json`, `.model`, `.regions`, `.pcs`, `flamegraph.html`, `replayed.json` |
| `comparison/` | `comparison.md`, `comparison.json` (every sample) |
| `scaling.md` | the repeat-scaling table |
| `build.log`, `model-run.log`, `comparison-run.log` | detailed build, model and comparison output |

Later stages read `hardware/firmware.elf` and `model/benchmark`. Write their
output elsewhere (the next pages use `build/captures/…-sweep`, `…-step` and
`build/reports/`), so rebuilding a report cannot replace raw measurements.
