# After: optimized planner

Run the same 256 `random-short-retarget` inputs through the optimized planner:

```sh
./examples/servo-isr/after/run.sh
```

Open `build/servo-isr/after/flamegraph.html`; the JSON and Markdown report are beside it.
An optional argument selects another output directory.

`src/` contains the planner and its root/integer-square-root helpers, copied
unchanged from the source checkout. It replaces the frozen solver's repeated
bisections with specialized root calculations. Inputs, audits, and measured
boundaries are shared with the before example.

After running both examples, use `python3 examples/servo-isr/compare.py` to compare
instruction counts and modeled cycles. The solvers pass the same invariants;
small numeric differences mean their raw output digests need not be identical.

This is a QEMU example, not a hardware-validated controller. See the root
README for dependencies and model limitations.
