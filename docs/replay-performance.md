# Replay the same trace faster without changing its counts

Python replay and flamegraph generation took 240 seconds for the optimized
servo-planner example. Predecoding instructions and accumulating flamegraphs
by group reduced that to 70 seconds on the same saved trace.

## Recorded before/after result

These are single-run measurements, not medians. They include Python startup,
ELF disassembly, trace replay, JSON output, and HTML generation. They exclude
compilation and QEMU collection. Both runs used CPython 3.14.10 on an Intel
Xeon E5-1650 at a nominal 3.20 GHz, Linux x86-64.

| Measurement | Previous implementation | Optimized implementation |
|---|---:|---:|
| Wall time | 240.42 s | 69.83 s |
| User CPU time | 238.49 s | 69.36 s |
| System CPU time | 0.51 s | 0.06 s |
| Maximum RSS | 450,636 KiB | 116,052 KiB |

That is **3.44× faster**, with **74% less peak memory**. The input was
`build/servo-isr/after/benchmark.pcs`: 91,236,172 bytes, containing 22,809,043
PCs. Its SHA-256 was
`96cd67619ad04700b8ad3e7710702734833778b4fc9694abb12cb592905e2b5b`.

The before/after counter JSON matched byte for byte. The complete parsed
flamegraph trees matched exactly, including node names, cycle sums, calls,
instruction execution counts, and ordering. Separate drDRO checks matched
counter JSON, binary model exports, and flamegraph trees for M3, M4F, and M7.

Local raw records are retained under `build/replay-performance/`:

- `before.time`, `after.time`: `/usr/bin/time` results.
- `before.json`, `after.json`: counter outputs.
- `environment.json`: interpreter, machine, input hashes, and source hashes.
- `baseline-source/`: the previous Python implementation, saved before editing.

These local artifacts live in ignored build output; this document preserves
the measurements even if the build directory is removed.

## What changed

1. **Decode once per ELF instruction.** Records contain symbol names/IDs,
   all eight cost variants, literal addresses, call/IT/load-store flags,
   instruction labels, and M3 fetch-line addresses. Replay no longer parses
   assembly text or resolves symbols for every executed PC. Binary model
   export consumes the same records.
2. **Accumulate self costs, then total once.** Each executed instruction
   updates one leaf under the current call-tree node. A return-address index
   handles normal returns, recursion, and skipped frames without scanning the
   whole stack per instruction. A postorder traversal computes inclusive costs;
   its finalized result is memoized and invalidated if more instructions arrive.
3. **Share one tree per declared group.** Explicit sample counts assign calls
   directly to group trees; sample boundaries still reset the dynamic stack.
   Per-sample instruction/cycle series remain separate. Legacy declarations
   without counts retain a per-sample fallback until counts can be inferred.

The streaming loop now keeps its state in local variables. M3 replay reuses
zero memory counters and predecoded fetch-line tuples rather than allocating
and sorting temporary collections for every instruction. None of these changes
alters the timing rules, cache state across markers, or trace/plugin formats.

## Reproduce the timing

Keep the input ELF, semihost output, and PC trace unchanged between runs. From
the ittybench root:

```sh
/usr/bin/time -f 'wall_seconds=%e\nuser_seconds=%U\nsystem_seconds=%S\nmax_rss_kib=%M' \
  -o /tmp/replay.time \
  python3 harness/count.py build/servo-isr/after/benchmark.elf - \
    build/servo-isr/after/benchmark.out --cpu m3 --ws 1 \
    --pc-trace build/servo-isr/after/benchmark.pcs \
    --flamegraph /tmp/replay.html > /tmp/replay.json
```

Use `build/replay-performance/baseline-source/count.py` in place of
`harness/count.py` to rerun the locally saved baseline. Its adjacent modules
must stay with it. Cache warmth and background load can affect wall time;
compare several runs before drawing conclusions about smaller differences.
