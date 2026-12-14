# How collection and replay stay fast

A trace can visit the same instruction millions of times. The harness avoids
parsing that instruction millions of times, and avoids writing a trace at all
when only region totals are needed. It still executes and counts every
instruction; there is no workload sampling or shortcut around repeated loops.

## Aggregate inside QEMU when totals are enough

`harness/run_fast.sh` loads a C plugin that updates region totals as QEMU
executes. It writes aggregate records rather than one text line per executed
instruction. Python reads those records to produce the usual JSON result.

The plugin gets instruction metadata and cost tables exported by `count.py`.
When QEMU translates an instruction, the plugin finds its metadata and passes
a pointer to the execution callback. The callback does not need to parse
assembly or resolve symbols. Costs use integer units, including sixteenths
of a cycle for M7, rather than floating-point calculations in the hot path.

The next executed PC resolves the previous instruction's branch direction,
so charging an instruction is delayed until that next PC arrives. Cache and
other replay state still advance through untimed setup and audits. Aggregating
the output does not mean executing only the marked regions.

Register reads are selective: M7 integer divides request their numerator and
divisor, while ordinary instructions do not pay for a register snapshot.
The measured operand bucket can override the static divide fallback.

## Keep detailed traces compact and stream them

Set `QB_PC_TRACE` when a flamegraph or later replay is needed. The plugin then
writes each PC as a four-byte integer, without repeating disassembly text,
symbol names, or formatting on every visit. M7 integer-division operands go
in the separate `.divs` sidecar.

Python reads the PC stream in bounded chunks. It does not load the entire
execution history into memory. Ordinary counting retains per-input totals
and profiles; a flamegraph additionally retains its accumulated call trees.
Full instruction logs are optional and select one input.

The text trace remains useful as an independent collection path, but binary
PCs avoid its text volume and parsing work. Neither format removes repeated
visits: ten executions of one loop instruction remain ten events.

## Decode each distinct instruction once

Before replay, `count.py` disassembles the ELF and builds a record for each
instruction address. It resolves the symbol, instruction size, literal address,
call and IT flags, load/store information, label, and fetch-line metadata once.

Static cost choices are precomputed for the eight combinations of branch
outcome, memory/dependency context, and IT state. The replay loop looks up a
record and selects a variant rather than reparsing operands and classifying
the instruction on every visit. Dynamic division operands and cache state
remain dynamic; the table is not a cached answer for every execution of a PC.

Binary model export uses these same records. Python replay and plugin
collection do not maintain separate handwritten instruction-cost tables.
The tradeoff is upfront decoding and a metadata record per distinct address,
which pays off when loops revisit those addresses.

## Add flamegraph costs at the leaves

Each executed instruction updates its instruction leaf under the current
call-tree frame. It does not add the same cost to every ancestor on every
visit. After collection, one postorder traversal adds child totals to compute
inclusive function costs and prepares the display tree.

Finalized trees are cached for later consumers. Adding another instruction
invalidates that cache. The instruction PC keys the leaf, so replay need not
format or hash a fresh disassembly label on each execution.

A return-address index finds matching frames without scanning the whole call
stack for every ordinary instruction. Stack changes handle calls, returns,
and symbol-crossing tail transfers. This is bookkeeping for the single-thread
fixture, not an interrupt unwinder.

## Share trees across samples of a group

A declaration such as `fractional-sync 64` tells replay which 64 samples belong
together. Their instruction costs accumulate directly into one group tree,
while each sample still has its own instruction/cycle totals and starts with
a fresh dynamic call stack. There is no need to build and then merge 64 copies
of the same tree structure.

Old declarations without explicit sample counts retain per-sample trees until
the group sizes can be inferred. Explicit counts avoid that extra storage and
merge work. Tree memory follows the distinct call paths and instruction leaves,
not the number of executions of a hot instruction.

## Keep the Python loop small

Replay keeps frequently used state and operations in local variables. It
reuses zero memory-stat counters and predecoded M3 fetch-line tuples rather
than allocating temporary collections and recomputing line boundaries for
every instruction. These are small savings applied to every event in a long
stream.

The remaining work still grows with the number of executed instructions.
Collection uses one instruction per QEMU translation block and runs a callback
for each execution, so it still pays substantial per-instruction overhead.
Request aggregate totals when that is enough; retain a compact trace when
instruction attribution is worth the storage and replay time.

These implementation tricks do not change the timing rules. Tests compare
plugin, text, and compact-PC results, and flamegraph leaf sums must equal the
counted region totals. That checks implementation consistency, not hardware
timing accuracy; see [using estimates](using_estimates.md) for interpretation.
