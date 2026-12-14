# Servo planner before/after

Compare the frozen bisection planner with the optimized planner on 256 shared
`random-short-retarget` inputs. From the repository root:

```sh
./examples/servo-isr/before/run.sh
./examples/servo-isr/after/run.sh
python3 examples/servo-isr/compare.py
```

Open `build/servo-isr/before/flamegraph.html` and
`build/servo-isr/after/flamegraph.html` for the two profiles.

- `before/`: frozen solver and its entry point.
- `after/`: optimized solver and its entry point.
- `common/`: shared inputs, untimed audits, driver, and headers.
- `run.sh`: shared build, collection, replay, and reporting steps.
- `compare.py`: compare completed runs.

Despite the directory name, this example measures only trajectory preparation,
not a complete servo ISR. Setup, audits, interrupt handling, and physical plant
behavior are excluded. Physical motion safety is not validated.

[`TIMINGS.md`](TIMINGS.md) records measured, estimated, and estimated upper cycles
for the L152 and F446, with an automated ST-LINK/GDB rerun. Variable-latency cost
estimates aim to lean slightly high, but the unmodeled load/store bus can make
`memcpy` and other copy loops underestimate. Neither the point nor the upper
estimate is guaranteed conservative. See the root README for dependencies and
[`harness/TIMING.md`](../../harness/TIMING.md) for the policy shared by all profiles.
