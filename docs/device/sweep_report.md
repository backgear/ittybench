# Compare measured intervals with the cycle model

`sweep_report.py` displays device disassembly beside estimated and actual cycle
counts for each breakpoint pairing. It reads a checkpointed snapshot of an
ongoing sweep; collection does not need to stop or restart. It never connects
to the probe or writes into the collection directory.

For the current servo-after H750 collection:

```sh
cd /home/claude/ittybench-cyccnt
python3 harness/device/sweep_report.py build/cyccnt-sweep-h750-overnight \
    --model-prefix /home/claude/ittybench-device/build/device-model/h750/after/benchmark \
    --output build/cyccnt-sweep-h750-report
```

Open `build/cyccnt-sweep-h750-report/index.html` in a browser. The file is
self-contained: no server, network requests, or JavaScript packages are needed.
Rerun the command and reload the browser to include newly completed runs.
Generating a report does not change the collector or its resume checkpoint.

`--model-prefix PREFIX` reads `PREFIX.elf`, `PREFIX.pcs`, and `PREFIX.out` from
an existing QEMU run. It does not build or launch QEMU. The default CPU and wait
states follow the board: L152 uses M3/1 WS, F446 uses M4F/3 WS, and the H7 boards
use M7/3 WS. `--cpu` and `--ws` override those choices explicitly.

## Read the columns

The left side follows **QEMU execution order**, not sorted static addresses. A
loop therefore displays the same instruction repeatedly. Checked mappings show
the device PC and device disassembly, with the corresponding QEMU PC in brackets.
Hover over an instruction to see its QEMU disassembly. An instruction without a
checked device mapping is labelled QEMU-only.

The single instruction-estimate column comes from the existing cycle model.
It is not a measured per-instruction cost. Each pairing has a separate group of
three columns on the right:

- **Estimated:** model point estimate and `[low–high]` band for the interval.
- **Actual:** minimum and maximum of the matching repetitions, plus sample count.
- **Actual − est.:** the corresponding difference range, without subtracting
  debugger overhead.

Cells span the executed rows in **[start hit, end hit)**. They include any calls,
returns, or taken branches executed between those hits, even if those PCs lie
outside the static address range of the endpoints. The endpoint instruction is
excluded, because GDB stops before executing it. Scrolling can clip a cell; its
original execution-row bounds remain printed inside it.

Each pairing keeps its own columns, including overlapping coarse and fine
intervals. Repetitions are combined only when both endpoints match the same
occurrence in the QEMU trace. Hover over a cell for its individual actual values,
median, occurrence, and batch IDs. A repeated visit within one run is a separate
occurrence, not another repeat of the first visit.

Use the symbol/pass filters and pairing pages to limit horizontal width. Use the
execution-row controls to page through long intervals and later loop visits.
The marker-only controls and diagnostics are in expandable tables below.

## What the tool checks

The renderer reads the checkpoint before the plan and consumes only completed
runs. It verifies the saved hardware ELF hash. For every consumed run it checks
that the breakpoint manifest agrees with the plan and that the normalized hit
records agree with the archived raw GDB log.

Device and model code need not have the same absolute addresses or byte offsets.
Shared named code symbols identify corresponding ranges. `benchmark_main` maps
to the QEMU fixture's `main`; the device runtime's own `main` does not. Aliases
at one address share a range.

Within a range, the renderer computes an exact longest-common-subsequence
alignment of instruction sizes, mnemonics, and operands. Relocated symbolic
branch addresses and PC-relative literal-pool placement are normalized. A match
is accepted only if it is mandatory and one-to-one in **every optimal
alignment**, not merely one alignment selected by a diff heuristic. Repeated or
reordered instructions with ambiguous correspondence remain unmapped. Changed
instructions do not invalidate otherwise unambiguous instructions later in the
function. The dynamic-programming tables cost O(n×m) time and space once per
corresponding symbol range.

Local branch target offsets are normalized for alignment, then checked against
the resulting instruction mapping. A branch is accepted only when both targets
map to each other, even if their byte offsets differ. Mapping failures propagate
to branches targeting those instructions, not to an entire suffix. There is no
nearest-PC matching or fuzzy register/operand comparison.

Before accepting an interval total, every traversed model instruction must have
a unique device mapping. Sequential execution cannot jump across an unmatched
device insertion, and a mapped call must have a matching return site. Thus two
matching endpoints do not hide a known insertion or deletion in between.

The begin/end markers are explicit boundary mappings: their implementations
intentionally differ between the device and QEMU fixtures. Device-only runtime
functions generally have no QEMU mapping and receive diagnostics, not estimates.

For each pair, the complete sequence of start/end breakpoint hits must match the
QEMU sequence, including repeated visits. A missing or reordered hit rejects the
run's pair. Only adjacent start → end hits form an interval. An earlier start is
not matched across another start to manufacture a longer interval. This checks
the observed breakpoint path, not every unobserved hardware branch.

Actual cycles come from the two raw counters in that **same reset/run**, with
32-bit wrap handled. Model interval costs include the complete trace prefix's
fetch/pipeline state; the renderer does not replay every interval from a cold
cache. The model's begin-marker body remains excluded, as in ordinary counting;
hardware timestamps can include device marker/runtime overhead.

## Other input formats

Explicit paths can replace `--model-prefix`:

```sh
python3 harness/device/sweep_report.py COLLECTION \
    --model-elf MODEL.elf --pc-trace MODEL.pcs --groups MODEL.out \
    --cpu m7 --ws 3 --output REPORT
```

`--qemu-log MODEL.log` accepts QEMU's text `-d exec,nochain` log when collected
with one instruction per TB. It handles a logged TB whose execution prologue
subsequently rejects it. Binary `.pcs` input is preferable when available.

The report can also reuse a decoded model log:

```sh
python3 harness/device/sweep_report.py COLLECTION \
    --model-elf MODEL.elf --model-log REPORT/model-instructions.jsonl \
    --output ANOTHER_REPORT
```

This JSONL is generated by `count.py --instruction-log FILE
--instruction-sample N`. It is **not** the aggregated `benchmark.json` or an old
function-entry event log. Its header records sample, model ELF hash, CPU, wait
states, and model source hashes. Instruction rows record their PC, disassembly,
cumulative estimate before execution, and incremental low/estimated/high cost.
The renderer checks its hash, sample, instruction boundaries, and cumulative
costs before using it. Ordinary counting output is unchanged by this export.

## Saved outputs and remaining limits

- `index.html`: the standalone interactive disassembly view.
- `report.json`: the complete report data, including diagnostics, controls,
  per-run hit counts, checked display mappings, and input/source hashes.
- `intervals.jsonl`: one measured interval per run/occurrence, before combining
  repeats. Each record identifies its batch, pairing, repeat, model execution
  bounds, estimated band, and actual cycle delta.
- `model-instructions.jsonl` and `model-summary.json`: replay artifacts when the
  input is a raw binary or text QEMU trace.

Report files are replaced atomically. The HTML remains a snapshot until the
command is run again. Old pre-overnight sweep logs lack the archived runs and
checkpoint needed for this verifier.

The renderer does not correct the observer effect. A breakpoint in a hot loop
can add disturbance on every visit, even with one pair per reset. Red cells mark
an actual range extending outside the estimated band; they do not prove the
instruction model is wrong. Use the periodic controls, fixed repeats, and
uninterrupted measurements before changing instruction costs. Likewise, matching
sparse breakpoint hits does not prove that all intervening hardware branches
matched QEMU. Input/build provenance and the fixture audits still matter.
