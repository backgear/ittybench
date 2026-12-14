# Collect hardware timings and reconcile them with the model

```c
/* examples/division/main.c: operand setup and checks are outside the markers. */
static volatile uint32_t numerators[]   = {1, 255, 65535, 0xffffffffu};
static volatile uint32_t denominators[] = {1,   3,     7,           3};
static const uint32_t expected[] = {1, 85, 9362, 1431655765};
static volatile uint32_t result;

__attribute__((noinline)) uint32_t divide(uint32_t n, uint32_t d) { return n / d; }

int main(void) {
    semi_puts("division 4\n");              /* fixture name and input count */
    for (unsigned i = 0; i < 4; ++i) {
        uint32_t numerator = numerators[i];
        uint32_t denominator = denominators[i];
        mark_begin();                     /* start this input's measurement */
        result = divide(numerator, denominator);
        mark_end();                       /* end this input's measurement */
        CHECK(result == expected[i]);     /* Check outside the marked region. */
    }
    return 0;
}
```

The **division fixture** runs **four samples**. Here, a sample is the input
arguments to division: a numerator and denominator. The fixture checks each
quotient outside the marked region. The examples provided with ittybench
contain named fixtures; reports also call them groups. A fixture is free to
carry state between samples, as long as it's deterministic.

Run the [complete example](../../examples/division/README.md) on the M3 model:

```sh
examples/division/run.sh m3
```

```text
fixture            sample   numerator  denominator  instructions    cycles  cycles/insn
division                0           1            1             6     24.00       4.0000
division                1         255            3             6     24.00       4.0000
division                2       65535            7             6     24.00       4.0000
division                3  4294967295            3             6     24.00       4.0000
```

Each of these four inputs executes six counted instructions and takes
24 estimated cycles: an average of four cycles per instruction, not a fixed
cost for each instruction. These are actual output values from the generic
M3 model with GCC 16.2.0, `-Os`, and one modeled flash wait state. QEMU counts
the instructions; the model estimates the cycles. On hardware, we ask the
cycle counter how many cycles the sample took to execute.

Cycle cost is not generally constant. Try `examples/division/run.sh m7` with
the H723/M7 model: the same instruction count gives different estimated cycle
counts for these samples.

## How do we account for overhead?

The marked region includes some harness code as well as the work under test.

1. **Keep it small relative to the work.** For a single division, it isn't:
   setup and marker handling are a substantial part of the measurement.
2. **Constant work is constant.** With the same harness, its constant work
   contributes to both measurements. That makes comparisons more useful than
   absolute totals, provided the overhead is small relative to the work under
   test (see point 1).
3. **Separate the function.** Usually the marked region calls a function.
   The QEMU flamegraph separates its modeled costs from the surrounding
   harness code; the example writes `flamegraph.html` beside its results.
4. **Measure it when needed.** This is useful when modeling a new chip, or
   simply to see what the harness costs. See the example's
   [overhead example](../../examples/division/README.md#why-include-zero-repeats)
   for an overhead measurement using a separate loop.

## The Harness

The three measurements work together. Normal execution gives the overall
cycle count. Function-entry breakpoints help locate where the time goes, and
single-stepping shows the instruction-level details. The latter two introduce
measurement errors, but together they help identify which parts are fast or
slow.

Use that breakdown to build and test explanations: cache hits and misses,
flash accesses and wait states, or instruction dependencies. Replay the same
execution with those mechanisms modeled, then compare the whole sample,
function intervals, and instruction breakdown again. The goal is to explain
the differences, not make one imperfect measurement agree with another.

These benchmarks measure isolated ISR bodies with interrupts disabled, not
an application's interrupt schedule. See [using estimates](../using_estimates.md)
for interpreting the results and the goal of slightly high estimates.

## 1. Record start-to-end cycles for each fixture input

For hardware and QEMU ELF files compiled as similarly as possible, record the
cycle count between the start and end of each fixture input. Use the same
source and input data, compiler version, optimization, CPU/FPU flags, and
floating-point ABI wherever possible. The hardware build adds its startup and
counter runtime; the QEMU build adds its own startup and marker handling.
Keep both ELFs and sources rather than assuming a later rebuild is identical.

The mechanics, commands and results for this step are in
[Record start-to-end cycles](normal.md).

## 2. Localize with breakpoint intervals

Use the symbol pass of a [deterministic sweep](sweep.md) to find where each
function entry appears in the execution trace. Breakpoints at function
entries disturb execution less than stopping at every instruction. Match
those visits against the QEMU trace and use the intervals as a function-level
cross-check.

The collector also schedules denser instruction pairs, but those did not
provide a useful instruction-level reference. The detailed breakdown comes
from single-stepping below, not from increasing breakpoint density.
Each interval's endpoints come from the same reset; repeats and independent
controls help reveal how much the breakpoints disturb execution.

The collection commands and report are in [the sweep guide](sweep.md#run-it-on-the-f103-division-example).

## 3. Single-step selected inputs

[Single stepping](step.md) supplies the instruction-level details: it records
PC and counter after each GDB `stepi`, with all breakpoints removed during the
selected path.

Stepping can make a function's total two or four times its normal cost—or,
confoundingly, reduce it to roughly a quarter. L4 branch timing is one example:
stepping can hide normal fetch and refill costs. Its model is less well
calibrated as a result; we mostly defer to F4 timing data for L4.

When analyzing the trace, use the function intervals from localization to
anchor the total, then use the step data to distribute that cost within the
function.
This gives an estimated instruction breakdown, not isolated instruction
latencies. The reports preserve the raw data; they do not automatically
perform this redistribution.

The step collector, path check and report commands are in
[the stepping guide](step.md#read-cyccnt-after-each-instruction).

## 4. Interpret the differences

Before reading a difference as model error, reconcile the boundaries.

Harness firmware deltas start and end at counter reads **inside**
`device_begin`/`device_end`. Marker controls and debug captures run from
`mark_begin` entry to `mark_end` entry. QEMU costs follow its marker convention
and exclude the begin-marker body. Their wrappers and observer effects differ;
do not silently shift totals to make them match.

Hardware and QEMU commonly place the same code at different absolute
addresses. The reports account for that: they match by symbol and checked
instruction-sequence alignment, not nearest addresses, so a layout shift alone
costs nothing as long as the function bodies match. A body that compiled
differently, such as different register choices, leaves instructions
unmatched. Those produce diagnostics rather than invented hardware costs, and
a changed execution path does the same. A step-path divergence stops further model
attribution; do not treat its unmatched tail as calibrated data.

Use whole-input normal results to judge the overall miss, intervals to locate
it, and step/histogram results to form a hypothesis. Confirm that hypothesis
with an uninterrupted run or an independent interval control.

## Architecture and probe gotchas

- **F103/M3:** the division example uses internal 8 MHz HSI with zero wait
  states and no stepping correction.
- **M3 SRAM fetch (F103 and L152):** the shared M3 model applies its flash-fetch
  and literal-wait rules to SRAM too, instead of modeling the SRAM bus.
  This gap was observed in the L152 measurements; the F103 division example
  runs from flash, so it does not test SRAM execution. See [the M3 page](../m3.md).
- **F446/M4F:** the F411-style cache model is a proxy. SRAM software-breakpoint
  step-over can distort short intervals; a six-cycle stopped divide interval
  is not an isolated divide latency.
- **L431/L4:** stepping can distort SRAM and flash in opposite directions.
  In the saved 80 MHz cached checks, the marked RAM ALU test took 153 cycles
  under marker controls but 659 when stepped; the flash counterpart was 183
  versus 145. Stepped branch instructions can also hide normal refill costs.
  The L4 model is incomplete; we presume its timing is broadly similar to F4,
  even though these measurements cannot demonstrate that cycle by cycle.
  Do not repair this with a universal subtraction or assume a probe firmware
  bug. Use [L431 setup](l431.md) and the
  [identical flash/SRAM checks](../../examples/cyccnt-checks/README.md).
  Its HSE build requires the ST-LINK clock to reach OSC_IN; it does not fall
  back silently. Collection success and optional firmware-restore success
  are separate: the saved matrix retained data despite a later restore failure.
- **H750/H723/M7:** the runtime unlocks DWT and enables caches. Debug stepping
  can serialize work that normally overlaps or dual-issues. The experimental
  eleven-cycle subtraction is consistent on both M7 chips observed.
- **All boards:** verify the actual device and ELF. Do not let two OpenOCD/GDB
  sessions share the probe. Keep failed attempts, raw values, and source hashes.

Report defaults map F103 to M3/0 WS, L152 to M3/1 WS, F446 to M4F/3 WS, L431 to the M4F proxy
with 4 WS, and H7 to M7/3 WS. These are model settings, not detected hardware
flash configurations. Override `--cpu`/`--ws` on replay when appropriate; the
16 MHz L431 experiment, for example, must not inherit the 80 MHz default.
