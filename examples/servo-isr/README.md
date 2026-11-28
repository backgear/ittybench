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
behavior are excluded. The planners are not bench-validated here. See the
root README for dependencies and cycle-model limitations.
