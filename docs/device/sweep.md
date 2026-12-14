# Sweep device cycle counts in a fixed order

`sweep.py` logs CYCCNT every time a selected breakpoint fires. It visits all
named code-symbol addresses first, then fills in a flat list of instruction
addresses at successively halved strides. The entry pass drops interior probes
in symbol ranges that were not entered. Batches spread probes across ranges,
rather than stopping repeatedly at neighboring instructions in one function.
Neither selection nor order depends on a timing discrepancy. Results from early
passes are available while the finer passes are still running.

## Run it on the F103 division example

First run [the division example](normal.md) on the board. That flashes the
board once, so the ELF the sweep checks is already uploaded:

```sh
examples/division/device.sh build/captures/f103-division-fn
```

Then sweep sample 0 and build the report. The sweep never flashes; it checks
the device ID and verifies the uploaded image first:

```sh
python3 harness/device/sweep.py \
    build/captures/f103-division-fn/hardware/firmware.elf \
    --board f103 --sample 0 \
    --output build/captures/f103-division-fn-sweep
python3 harness/device/sweep_report.py build/captures/f103-division-fn-sweep \
    --model-prefix build/captures/f103-division-fn/model/benchmark \
    --output build/reports/f103-division-fn-sweep
```

Add `--dap-id` only if your board needs it; see
[the debug-port ID](normal.md#find-the-debug-port-id). The report can run
while capture continues. Open `build/reports/f103-division-fn-sweep/index.html`
for actual intervals beside modeled intervals and disassembly, with each
pairing kept separate. `report.json` and `intervals.jsonl` hold the same
results for scripts. See [the report guide](sweep_report.md) for alignment and
verification rules.

`--sample` is the global zero-based marked input, across all fixtures. Here
0 is the first sample of `division`; samples 4–7 belong to
`division-repeat-0`. The collector executes the preceding calls after reset
because they can affect program and cache state. That also keeps collection
simple: run the same code with different breakpoints, rather than jumping
directly to the selected call.

The F103 has six hardware breakpoint slots. One is reserved for the end
marker, leaving at most five probe locations per run, so a full sweep resets
and reruns the sample with different breakpoint sets. `--plan-only` previews
the schedule.

## Other boards

Build and upload a fixture from this worktree, then sweep that exact ELF.
For the L152 drDRO fixture:

```sh
cd /home/claude/ittybench-cyccnt
pio run -d examples/drdro-isr -e m3 -t upload
python3 harness/device/sweep.py examples/drdro-isr/.pio/build/m3/firmware.elf \
    --board l152 --sample 0 --output build/cyccnt-sweep
```

For F446, use PlatformIO environment `m4f_f446`, the ELF under
`.pio/build/m4f_f446/`, and sweep option `--board f446`. The servo fixtures have
identical environments in `examples/servo-isr/before` and
`examples/servo-isr/after`. PlatformIO upload does not check the device ID;
select the environment for the board actually connected. The sweep checks the
ID and verifies the uploaded image before collecting measurements.

For the H750 fixture:

```sh
pio run -d examples/drdro-isr -e m7_h750 -t upload
python3 harness/device/sweep.py examples/drdro-isr/.pio/build/m7_h750/firmware.elf \
    --board h750 --sample 0 --output build/cyccnt-sweep-h750
```

The `m7` environment builds for H723; use its ELF and sweep option `--board h723`.
Both M7 environments retain the existing CMSIS reset-clock setup, cache enables,
and DWT unlock. H750 retains its 128 KiB flash limit.

For the transplanted L431, use `m4f_l431` (HSI16) or `m4f_l431_hse`
(ST-LINK OSC_IN), both at 80 MHz, with `--board l431`. See [L431 setup](l431.md)
for clock wiring, memory limits, and the provisional F411-based model comparison.

The standalone runner supports L152, L431, F446, H750, and H723 fixtures. It does not build, flash,
or change the cycle model. Use `--plan-only` to inspect the entry schedule and
all candidate interior PCs without starting OpenOCD or connecting to a device.
The final interior schedule requires the entry-pass results. The output directory
must be new unless `--resume` is supplied.
`--sample` is the absolute, zero-based marked input, not a scenario-relative index.
The default boundary symbols are `mark_begin`, `mark_end`, and `device_done`;
options can override their names.

## What each reset measures

The first run has only the boundary stops and records a whole-input control.
Entry runs use up to five entry PCs and the end marker. Interior runs use
**one interval pair per reset**, the end marker, and an early-exit guard at
`device_done`: four hardware breakpoints when both endpoints are in flash.
Unused slots stay unused to avoid disturbance from an unrelated pair.
Before each batch, the runner:

1. Resets and halts the device.
2. Runs to the selected begin-marker hit, skipping earlier marked inputs.
3. Reads the origin CYCCNT and removes the startup breakpoints.
4. Installs the batch's points and the end marker.
5. Logs CYCCNT at **every hit** of every point, continuing after each hit.
6. Stops at the end marker, writes the results, and starts the next reset.

A loop visiting the same instruction ten times produces ten records. Aliases at
one address share a breakpoint and retain all their names. A point not executed
in the selected input gets a `missed` record; it is not silently dropped. The
end marker is recorded in every batch. The instruction passes use decoded Thumb
instruction boundaries, not byte strides, and skip addresses already scheduled
in earlier passes. Batches never mix passes.

After the entry pass, keep interior probes only in ranges whose entries fired.
A range starts at a named code-symbol address and ends at the next distinct
code-symbol address, not at a guessed return instruction. Aliases share a range;
local labels can split a function into several ranges. Also retain the range
containing the begin marker's LR return address: its caller entered before the
timed region, but can still execute between the markers. Keep any unnamed prefix
conservatively. This is a loose reachability filter, not a control-flow analysis.

For each new instruction-grid PC, pair it with the preceding grid PC, clipped
to the current symbol entry. Both endpoints are measured again in the same run,
even if the anchor was already measured in a coarser pass. For example, after
measuring `(64, 128)`, the next pass measures `(64, 96)` with a fresh timestamp
at 64. Never subtract a saved timestamp from an earlier reset.

Queue pairs by symbol range and visit the ranges in round-robin order. Measure
each pair three times, resetting before each repetition (`--repeats`, default 3).
Run a marker-only control after every 32 pair runs (`--control-every`, default 32)
and at the end. Repeats and controls follow a fixed schedule, not measured noise
or discrepancy. Each interior batch records `pair_index` and zero-based `repeat`;
the pair's PC endpoints identify its range. A hot endpoint can still fire many
times. Reaching the end marker finishes the run; reaching `device_done` without
that marker fails the run. Short entry batches also use that spare guard.

Function lengths choose the initial stride, but do not set the grid's alignment.
The initial stride is the largest power of two no greater than the longest
symbol extent's instruction count divided by `--coarse-points` (default 4),
with a minimum of 1. For a longest function of 273 instructions, the passes are
64, 32, 16, 8, 4, 2, and 1. Every pass samples the same flat instruction list;
it does not restart at function boundaries. Symbol aliases share an extent.
This is only a static density rule; it does not inspect measured cycle counts.

SRAM points use software breakpoints because these cores' FPB comparators cannot
cover SRAM. Probe breakpoints are installed after startup has copied RAM code.
The begin and done markers must be executable at their linked addresses before
startup, as they are in the existing flash-resident fixtures.

## Read results before the sweep finishes

- `plan.json`: ELF SHA-256, input index, exact PCs, symbol aliases, and batches.
  `candidate_points` lists the unfiltered PCs. Initially `points` and `batches`
  contain only the control and entry passes. After that pass, the file is
  replaced atomically with the selected interior schedule, entry hits, live
  caller PCs, and retained ranges. Each interior batch has a `pairs` array with
  `start` and `end` PCs; its `points` include the remeasured anchors. `points`
  at the top level describes candidate target PCs, not these repeated anchors.
- `firmware.elf`: a copy of the input ELF. All runs use this snapshot, so a
  rebuild elsewhere cannot change a collection in progress.
- `results.jsonl`: hit records in execution order, flushed and synced after each batch.
  `batch` and `phase` identify the reset/run; `pc`, `names`, and `cyccnt` identify
  each stop. `cycles` is CYCCNT minus that batch's begin timestamp, modulo 2³².
  `kind` is `begin`, `hit`, `end`, or `missed`; missed points have null `cycles`.
  The `begin` record includes `caller_pc`, the normalized LR return address.
- `breakpoints.jsonl`: one placement per selected-region breakpoint per batch,
  written before running GDB. Records contain `event: "breakpoint"`, `pc`,
  `batch`, `phase`, and `role` (`probe`, `end`, or `guard`). These are intended placements;
  a GDB failure can prevent the batch from running.
- `gdb/000000.gdb`, `gdb/000000.log`, etc.: commands and raw debugger output
  for every batch, including failed or timed-out attempts. Resuming overwrites
  only the interrupted attempt's files.
- `last.gdb`, `last-gdb.log`, `openocd.log`: latest commands/debugger output and
  the server log. OpenOCD output is appended when resuming.
- `checkpoint.json`: count of completed batches, updated atomically only after
  results and breakpoint placements have been synced.

The terminal reports hit counts and end-marker cycles after every batch. Match
each pair's repeated hits against execution order in the QEMU trace before
subtracting its endpoint counters. Never subtract records from different batches
as though they came from one uninterrupted execution.

A disassembly comparison should give each pairing its own column group, labelled
with its endpoints, batch, and occurrence. Estimated and actual totals describe
the executed interval, including calls and branches between the endpoints. They
do not assign actual cycle costs to individual instructions. Overlapping ranges
remain separate measurements. [`sweep_report.py`](sweep_report.md) renders this
view from completed batches while collection continues, without connecting to
the probe or modifying the collection.

## Resume an interrupted collection

Rerun the same command with `--resume`. Use the original board, input, marker,
density, repeat, and control options. Timeout can change. For example:

```sh
python3 harness/device/sweep.py \
    build/captures/f103-division-fn/hardware/firmware.elf \
    --board f103 --sample 0 \
    --output build/captures/f103-division-fn-sweep --resume
```

Resume uses the saved ELF, verifies the uploaded image again, and continues after
the last checkpoint. It drops any uncommitted JSONL tail and repeats only that
interrupted reset/run. It reconstructs a partial entry pass from completed
results; a finished entry pass keeps its saved schedule. An already-complete
collection exits without connecting to hardware. Do not run two collectors on
the same directory or probe.

Old, pre-overnight-format collections cannot be resumed by this version. Keep
those results and choose a new directory for the revised sweep. Automatic retry
is deliberately absent: a failure stops collection for inspection.

## Limits

The schedule is deterministic; breakpoint timing is not an uninterrupted timing
measurement. Debug halts stop CYCCNT on the tested L152, but resuming and stepping
over breakpoints can change pipeline and fetch state. Repeated visits accumulate
that disturbance. Different batches stop at different PCs, so their end-marker
counts may differ. Use the control run and uninterrupted fixture measurements to
check a suspected counting error before changing instruction costs.

Sweeping a large ELF can take many resets. Every named entry is tested, but
interiors of unentered ranges are skipped. A branch into the middle of an
unentered range can defeat this simple filter; the saved entry results and
candidate PCs make that omission inspectable. The begin caller is retained, not
an unwound stack of all ancestors. The fixtures return to that caller before
the end marker. No automatic retry or timing-based search changes the schedule.
The hardware check rejects a mismatched board before running the fixture, and
the first batch (and first batch after resume) verifies the uploaded image.
The runner assumes exclusive use
of ST-LINK and the default GDB port, 3333.

## Read the F103 sweep

After the commands above:

The collector ends with the last resets of the schedule and a control:

```text
[231/232] instructions/1: 0 hits; end 28 cycles
[232/232] control: 0 hits; end 28 cycles
```

The report summarizes what it could pair:

```text
232/232 completed runs; 4 pairing columns; 12 intervals; 207 diagnostics
```

The four pairing columns, with identical values across the three repeats:

| Interval | Hardware | Model |
|---|---:|---:|
| `divide` → `divide+0x4` | 5 | 6 |
| `benchmark_main+0x26` → `+0x2c` | 10 | 14 |
| `benchmark_main+0x26` → `+0x2a` | 8 | 12 |
| `benchmark_main+0x2c` → `+0x2e` | 1 | 1 |

How to read this:

1. **The control is the whole region.** `end 28 cycles` is the marker-only run
   and equals the normal-run result for input 0, so breakpoints in the
   control did not disturb the total.
2. **Each interval is one reset.** Both ends come from the same run, so the
   hardware numbers do not mix resets. The first row is the `udiv`.
3. **Diagnostics are not failures.** Of the 207, 150 say an instruction
   "changed or has no unique mandatory alignment", and 18 say a local branch
   target has no counterpart. Both mean the hardware and model ELFs compiled
   `main` with different registers or instructions, so the aligner refused to
   pair them rather than guess. Another 24 say "no adjacent start → end hits in
   this input", and 15 say `device_begin` has no model symbol, because the
   model build has no device runtime. None of this means the run was wrong.
   Intervals that survive are safe to compare.
4. **Zero hits is a result.** On an example with no calls inside the marked
   region, nothing in the entry pass fires and the report has no intervals.
   Put the work in a named function, as this example does, so there is an
   entry to break on.

### Where the files go

For the commands above:

| Path | Contents |
|---|---|
| `build/captures/f103-division-fn-sweep/` | `firmware.elf` (copy of the uploaded image), `plan.json`, `checkpoint.json`, `results.jsonl`, `breakpoints.jsonl`, `gdb/` (one script and log per reset), `last.gdb`, `last-gdb.log`, `openocd.log` |
| `build/reports/f103-division-fn-sweep/` | `index.html`, `report.json`, `intervals.jsonl`, `model-instructions.jsonl`, `model-summary.json` |

Open `index.html` in a browser. Keep the report outside the capture so
rebuilding it never touches `results.jsonl`.
