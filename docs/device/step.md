# Measure every GDB instruction-step transition

`step.py` tests whether a uniform single-step path gives more consistent debug
cost than pairs of breakpoints. It resets to the selected begin-marker hit,
removes **all breakpoints**, then logs PC and CYCCNT before each GDB `stepi`.
It stops before executing the selected end marker. It never flashes firmware.

For the already-uploaded servo-after H750 fixture:

```sh
cd /home/claude/ittybench-cyccnt
python3 harness/device/step.py \
    examples/servo-isr/after/.pio/build/m7_h750/firmware.elf \
    --board h750 --sample 0 --runs 3 --output build/cyccnt-step-h750
```

Each repetition resets and verifies the uploaded image. The output directory
must be new. Do not run a paired sweep or another debugger on the same probe.
`--plan-only` writes scripts and snapshots without connecting. The default limit
is 100,000 steps and eight hours per run; `--max-steps` and `--timeout` override
those limits. The runner does not resume a partially stepped run.

## Read the delta against the previous PC

`steps.jsonl` is flushed after every stop. Each record contains:

- `run`, `index`, `kind`: repetition, zero-based stop number, and begin/instruction/end status.
- `pc`, `cyccnt`: current stopped PC and raw cycle counter.
- `cycles`: counter minus the begin timestamp, modulo 2³².
- `previous_pc`, `step_cycles`: the instruction just stepped and its raw
  stop-to-stop delta. The first record has null values for these fields.

The delta at the end marker belongs to the instruction before it, not the end
marker. `steps.tsv` adds the **previous instruction's disassembly** after each
completed run and when the driver exits, including on failure. Do not attribute
its delta to the current stopped PC.

The output also contains the ELF and step-loop snapshots, `disassembly.txt`,
`plan.json` with run status, per-run GDB scripts/logs, OpenOCD output, and a
`halt-check-NNN.json` for each repetition. Before stepping, two CYCCNT reads
separated by a 100 ms host delay must agree. A disabled counter or a counter
that advances while halted aborts the experiment.

## Limits

These are **raw debug-step costs**, not unperturbed instruction timings. Stepping
can flush pipelines, change cache/fetch state, affect interrupt handling, and
serialize execution. It may defeat the M7's normal dual issue. Repeating the same
path can expose stable overhead, but cannot establish that the overhead is
constant across all instruction classes.

A GDB `stepi` transition is logged by its actual source and destination PCs.
Do not infer a static one-instruction advance: IT conditions, folding, and debug
handling can make those transitions differ from a normal execution trace. The
fixture disables interrupts before the measured region; this experiment is not
a model of a live ISR's interrupt timing.

## Display an assumed step-overhead subtraction

Reports use raw cycles by default. For an optional assumed subtraction,
generate a standalone HTML report without modifying the captured data:

```sh
python3 harness/device/step_report.py build/cyccnt-step-h750 \
    --model-elf /home/claude/ittybench-device/build/device-model/h750/after/benchmark.elf \
    --model-log build/cyccnt-sweep-h750-report/model-instructions.jsonl \
    --subtract 11 --output build/cyccnt-step-h750-report
```

Open `build/cyccnt-step-h750-report/index.html`. Raw costs remain visible next to
`hardware minus 11`, and the subtraction can be changed interactively. Negative
results are not clamped. This constant is an explicit assumption, not an
independently calibrated measurement. The optional model inputs come from the
paired report's replay; omit both for a hardware-only view.

Matching completed runs are combined only when their full stopped-PC sequences
agree. `--run N` selects one completed run instead. Known device-only instructions
are left without a model estimate. A mismatched model execution sequence stops
further model attribution rather than guessing correspondence. Q# labels refer
to the paired report's model execution-row numbers; step indices include the
extra device runtime instructions.

The function table tracks observed calls, their return PCs, and direct tail
calls. Inclusive time runs from the callee entry stop through the stop after its
return, excluding the caller's call instruction. The correction subtracts 11
for every step in that interval. Exclusive time subtracts completed descendants.
Frames entered before capture or lacking an observed return are omitted, not
assigned invented exit times. Ranges across calls can reflect different work,
not just repeat noise.

Function totals cross-check the per-step bookkeeping. They are still stepped
measurements, not independent evidence of normal dual-issue throughput. A BL to
an interior label, as used by libgcc's FP normalization paths, is not counted as
a new function invocation; it can return directly to the outer caller.

Omit `--subtract` for the default raw view. Optional `--controls controls.json`
adds independent marker-only references to the page. The report checks their
board, sample, ELF hash, and marker addresses against the step capture. The
control format contains those fields plus `runs`, each with a `cycles` value;
`build/l431-hse-preflight/controls.json` is an example.

To compare every observed mnemonic with the model, first replay `count.py` with
`--instruction-log` using the current version. The log includes base cost bands,
added memory penalties, and replay context; these fields do not change the model
estimates. Regenerate the step report with that log, then run:

```sh
python3 harness/device/step_histogram.py build/cyccnt-step-h750-report/report.json \
    --output build/cyccnt-step-h750-histograms
```

Open the output **`index.html`**, not `harness/device/step_histogram.html`, which
is a source template without data. The page offers mnemonic, operand/context,
model-memory-penalty, and static-site splits. JSON, CSV, and Markdown versions
are written beside it. Width suffixes are merged; FP precision and condition
suffixes remain distinct. Histogram counts use one median across matching runs
per dynamic visit, not three copies of an identical observation. Each visit is
compared with its own model band when counting below/above-band results.

## Read CYCCNT after each instruction

Before stepping, the collector checks that CYCCNT is enabled and stays
stationary while halted. This excludes host waiting time from the deltas;
it does not remove the pipeline effects described above. The breakpoint
sweep does not run this check automatically, so establish halt behavior when
setting up a new board.

GDB reads PC and CYCCNT after each `stepi` and flushes the records to JSONL.
Each delta belongs to `previous_pc`, the instruction just executed. Counter
differences handle 32-bit wrap. Repeats show how consistent these stepping
costs are on the chip and debug setup; they are not normal instruction costs.

Collect the step trace with:

```sh
python3 harness/device/step.py \
    build/captures/f103-division/hardware/firmware.elf \
    --board f103 --dap-id 0x2ba01477 --sample 0 --runs 3 \
    --output build/captures/f103-division-step
```

This also verifies an already-uploaded image; it does not flash.

## Check the path against QEMU

We already have the entire executed PC trace from QEMU. For the same sample,
the hardware should follow the same benchmark path. The report checks that
path by mapping instructions between the two ELF layouts; absolute addresses
and harness wrappers can differ. Unmatched instructions produce diagnostics.
If the path diverges, the report stops attributing later steps to model
instructions. It also refuses to combine hardware repeats whose PC sequences
differ.

We now have a stepping cost for each executed instruction, matched to the
QEMU trace, even when that cost differs from normal execution.

For step/model reconciliation, first export the same input's model log,
then generate the report. Unlike the sweep report, this currently takes two
commands:

```sh
python3 harness/count.py build/captures/f103-division/model/benchmark.elf - \
    build/captures/f103-division/model/benchmark.out --cpu m3 --ws 0 \
    --pc-trace build/captures/f103-division/model/benchmark.pcs \
    --instruction-sample 0 \
    --instruction-log build/captures/f103-division/model/sample-0000.jsonl \
    > build/captures/f103-division/model/model-summary.json
python3 harness/device/step_report.py build/captures/f103-division-step \
    --model-elf build/captures/f103-division/model/benchmark.elf \
    --model-log build/captures/f103-division/model/sample-0000.jsonl \
    --output build/reports/f103-division-step
```

Open the report's generated `index.html`, not an HTML template in `harness/`.
The [histogram command](step.md) then groups its rows by mnemonic, operands,
context, and site without counting identical repeats as separate visits.

## Example: step the F103 division, read it

Step sample 0 of the flashed build three times, then export the model's
instruction log and build the report:

```sh
python3 harness/device/step.py \
    build/captures/f103-division-fn/hardware/firmware.elf \
    --board f103 --sample 0 --runs 3 \
    --output build/captures/f103-division-fn-step
python3 harness/count.py build/captures/f103-division-fn/model/benchmark.elf - \
    build/captures/f103-division-fn/model/benchmark.out --cpu m3 --ws 0 \
    --pc-trace build/captures/f103-division-fn/model/benchmark.pcs \
    --instruction-sample 0 \
    --instruction-log build/captures/f103-division-fn/model/sample-0000.jsonl \
    > build/captures/f103-division-fn/model/model-summary.json
python3 harness/device/step_report.py build/captures/f103-division-fn-step \
    --model-elf build/captures/f103-division-fn/model/benchmark.elf \
    --model-log build/captures/f103-division-fn/model/sample-0000.jsonl \
    --output build/reports/f103-division-fn-step
```

Each run reports the same totals:

```text
Run 3: 14 steps; 22 raw cycles
...
3 completed call frames; model path aligned: True
```

Open `build/reports/f103-division-fn-step/index.html` in a browser: that is
the report for humans. `report.json` in the same directory has the same rows
for scripts. For input 0 (`1 / 1`), each executed instruction appears with its
stepped hardware cycles (identical in all three runs) and the model's
estimate for the same instruction:

```text
step  address    in             instruction                 hw  model
   0  0x80001ec  mark_begin     b.w device_begin             1      -
   1  0x80002e4  device_begin   ldr r3, [pc, #8]             2      -
   2  0x80002e6  device_begin   ldr r2, [r3, #4]             2      -
   3  0x80002e8  device_begin   ldr r3, [pc, #8]             2      -
   4  0x80002ea  device_begin   str r2, [r3, #0]             1      -
   5  0x80002ec  device_begin   bx lr                        1      -
   6  0x800021e  benchmark_main mov r1, r9                   1      -
   7  0x8000220  benchmark_main mov r0, r5                   1      -
   8  0x8000222  benchmark_main bl divide                    1      3
   9  0x80001f4  divide         udiv r0, r0, r1              5      6
  10  0x80001f8  divide         bx lr                        1      3
  11  0x8000226  benchmark_main ldr r5, [pc, #164]           2      2
  12  0x8000228  benchmark_main str r0, [r5, #0]             1      1
  13  0x800022a  benchmark_main bl mark_end                  1      3
```

This listing is condensed from the report rows. A `-` means the model has no
counterpart: the hardware build's `device_begin` wrapper has no model
equivalent, and the model's own begin marker is not charged. The `divide()`
frame is steps 9 and 10: 6 stepped cycles against 9 modeled.

The report also carries a `corrected` value for each instruction. It differs
from the raw value only if you give the report a per-step subtraction, which
is an assumption and not a measurement. See
[the step-overhead subtraction](#display-an-assumed-step-overhead-subtraction)
above and the [M7 page](../m7.md). Here no subtraction was given, so
`corrected` equals raw.

<!-- TODO: add a screenshot of the step report's index.html. -->

How to read this:

1. **Identical repeats mean a stable measurement, not a normal one.** All three
   runs give 14 steps and 22 cycles, but stepping is not uninterrupted
   execution. The whole sample takes 28 cycles uninterrupted.
2. **`model path aligned: True` is the gate.** It says the hardware followed the
   same instructions as QEMU, so per-instruction rows can be compared. If it
   is False, stop; later rows are not calibrated data.
3. **Use the function interval for the total and the steps for the split.**
   The `divide` interval is 5 cycles uninterrupted, and the step rows show
   the `udiv` accounts for it.
4. **A step-versus-model gap is a hint.** The model charges 3 for `bx lr` where
   stepping shows 1. Stepping can hide the refill a branch normally costs,
   so this is a hypothesis to test with an uninterrupted run, not a
   measured return latency.

### Where the files go

For the commands above:

| Path | Contents |
|---|---|
| `build/captures/f103-division-fn-step/` | `firmware.elf`, `disassembly.txt`, `plan.json`, `steps.jsonl`, `steps.tsv`, `halt-check-NNN.json`, `run-NNN.gdb`/`.log` per repeat, `openocd.log` |
| `build/captures/f103-division-fn/model/` | `sample-0000.jsonl` (the model's per-instruction log) and `model-summary.json`, written by `count.py` |
| `build/reports/f103-division-fn-step/` | `index.html`, `report.json` |
