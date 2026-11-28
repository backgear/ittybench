# Before: bisection planner

Run all 256 shared `random-short-retarget` inputs through the frozen planner:

```sh
./examples/servo-isr/before/run.sh
```

Open `build/servo-isr/before/flamegraph.html`; the JSON and Markdown report are beside it.
An optional argument selects another output directory.

`src/MotionBaseline.c` is copied unchanged from the original test oracle.
`main.c` adapts its prefixed function names to the shared benchmark driver.
The planner performs 48 bisections for the moving-start peak solve. Setup
and continuity/finite/jerk audits are outside the marked planning region.

This is a QEMU example, not a hardware-validated controller. See the root
README for dependencies, model limitations, and the matching after example.
