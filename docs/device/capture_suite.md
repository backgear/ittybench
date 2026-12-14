# Capture H723 calibration data without changing a model

`capture_suite.py` measures drDRO and both g2 fixtures. It first collects three
uninterrupted executions of every input, then marker-only controls and raw step
traces for selected samples across their groups. All phases require the complete
fixture's correctness audits to pass. The collector does not import `m7.py` or
change instruction costs.

Build the frozen device inputs:

```sh
pio run -d examples/drdro-isr -e h723_calibration
pio run -d examples/g2-bezier -e h723
pio run -d examples/g2-dda -e h723
```

These environments select the installed Arm compiler from `/usr/bin`, matching
the g2 QEMU runner's default GCC 16.2 build. `ITTY_G2_TOOLCHAIN` can select another
toolchain directory. No LTO or fast-math is enabled. g2 C++ flags preserve C++17,
strict volatile bitfields, and the source's unsuffixed FP literals.

The g2 build hook extracts the live checkout at `G2_ROOT` (default `~/g2`). It
records hashes and changes only DDA's `.hot_func` section name to
`.RamFunc.g2_hot`, so CMSIS copies those kernels into physical H723 SRAM at
`0x24000000`. Bezier kernels stay in flash. Generated inputs and adaptation hashes
are in `build/device-inputs/`. The capture snapshots them alongside each ELF.

Connect the H723 and run:

```sh
python3 harness/device/capture_suite.py \
    --output build/h723-calibration --runs 3
```

**This flashes each supplied fixture**, first for full normal measurements and
then for stepping. It checks device ID `0x483` before programming and verifies
ELF load segments, including alignment padding. It checks the 64 MHz reset-clock
setup and enabled M7 instruction/data caches. Only one OpenOCD server owns the
probe. The output directory must be new; a failed attempt is preserved rather
than overwritten.

## Read the results

`report.md` and `plan.json` update after each completed phase/run. Each fixture
has archived sources, generated inputs, firmware/disassembly, debugger logs, and:

- `normal-000.json` through `normal-002.json`: every firmware self-timed sample,
  its group boundaries, clock, raw overhead calibration, and audit text.
- `normal-*.bin`: the corresponding complete `bench_results` memory dumps.
- `sample-NNNN/controls.json`: reset-separated marker-entry-to-marker-entry
  controls with no interior probes.
- `sample-NNNN/steps.jsonl`, `steps.tsv`, `plan.json`, `firmware.elf`, and per-run
  scripts/logs: compatible with `step_report.py`. CYCCNT must stay stationary
  during a 100 ms halt check. After the selected endpoint, the rest of the
  fixture runs to completion and must pass its audits too.

The live hardware data does not depend on a moving cost-model version. Align it
with whichever explicitly chosen model replay is to be evaluated later. The
[collection overview](normal.md#compare-the-saved-results)
shows the offline `compare_normal.py` command for group and per-input comparisons.

## Do not mix the timing boundaries

The uninterrupted runs execute with no breakpoint inside any measured region.
Their deltas start with the CYCCNT read inside `device_begin` and end with the
read inside `device_end`. The saved startup overhead is **not subtracted**.

Marker controls and stepping start at `mark_begin` entry and end at `mark_end`
entry. Those are matching endpoints for comparing controls against step sums,
but differ from firmware self-timing. Retain both raw values and account for
wrapper and observer costs explicitly; do not silently apply a fitted offset.

Bezier records 1,992 inputs, DDA 768, and drDRO 320. Their cycle-array capacities
are 2,048, 1,024, and 512 respectively, avoiding silent truncation at the runtime's
default 512 entries. The g2 DDA GPIO writes are still SRAM mocks, not real GPIO
bus measurements, and no exception-entry/exit latency is included.
