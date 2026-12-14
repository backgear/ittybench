# Narrow the Append overestimate

Two Append calls in input zero reproduce most of the overestimate in `InRange`.
They are invocations **1 and 7**, counted from zero within the marked input. We
exclude the two trivial early-return calls when choosing the smallest substantial
error. We do not rebuild or change the inputs between probes.

| Selected call, entry to return instruction | Hardware | Model | Hardware − model |
|---|---:|---:|---:|
| Append #1 | 3,290 | 3,416 | −126 |
| Append #7 | 9,723 | 9,920 | −197 |

`baseline-*.json` records these boundaries with no internal breakpoints. The
return instruction itself is excluded. Thus the whole-call discrepancies persist
without the finer probes installed.

## InRange accounts for most of both discrepancies

`inrange-body-*.json` brackets `InRange` at entry and its final `BX LR`, without
halting inside it. Every observed instance takes **481 cycles against 540
modeled**, an overestimate of **59 cycles**:

- Append #1 calls InRange twice: 118 cycles, about **94%** of its 126-cycle miss.
- Append #7 calls it three times: 177 cycles, about **90%** of its 197-cycle miss.

The third check occurs in the extra extrema-checking work of the last Append.
This explains most of the difference between the two selected calls as well as
most of each call's absolute error. No new arithmetic opcode is needed to
explain that pattern.

`split-*.json` divides Append into its prefix, integration/extrema work, and tail.
`inrange-*.json` brackets its first InRange call at the caller: **486 hardware vs
546 model**, a 60-cycle difference including call/return. The one-cycle difference
from the entry/return measurement is a reminder that breakpoint placements can
change pipeline/fetch state.

## Software-double comparison control flow is a concrete lead

`compare-*.json` brackets the first `__aeabi_dcmpgt` call in InRange. It repeatedly
measures **68 cycles against 78 modeled** in both selected Append invocations.
The comparison chain is:

```
__aeabi_dcmpgt
  __aeabi_cdrcmple       # swap operands
    __aeabi_cdcmple
      __cmpdf2
```

`wrapper-*.json` brackets the nested comparison call in `__aeabi_dcmpgt`: **55
hardware vs 63 model**, 19 occurrences. `leaf-call-*.json` brackets the `BL` to
`__cmpdf2` through its return to the caller: **31 vs 37**, 44 occurrences; one
shorter path measures 21 vs 26. Neither interval has an internal breakpoint.

We can place probes on a single branch's endpoints:

| Instruction boundary | Hardware PC | QEMU PC | Debug-halted interval, HW/model |
|---|---|---|---:|
| BL to comparison entry | `0x0800098e` → `0x08000900` | `0x2b9e` → `0x2b10` | 1 / 3, 45 times |
| BX LR to caller | `0x08000952` → `0x08000992` | `0x2b62` → `0x2ba2` | 1 / 3, 44 times |

These are `branch-*.json`, `return-branch-*.json`, and the equivalent explicitly
addressed `absolute-*.json`. The addresses identify actual instructions in these
ELFs, not source lines after a prologue.

**Do not turn those one-cycle debug intervals into architectural instruction
costs.** Breakpoints stop/refill the pipeline at the very boundary being studied.
For example, separately measured call/body/return pieces do not add exactly to
the unsplit call. The single-instruction probes make branch/refill costs a
concrete suspect; the unsplit 31-vs-37 and 68-vs-78 intervals establish that the
broader overestimate is real. We have not yet justified a general cost-rule change.

As a control, setting Cortex-M3 `ACTLR.DISFOLD` at the input's begin marker leaves
the first InRange call at **486 cycles**. (`inrange-unfolded-hardware.json` compares
with `inrange-model.json`.) IT folding changes other parts of the input, but does
not explain this 60-cycle InRange discrepancy.

## Repeat a probe quickly

First build the regular QEMU trace and upload the matching optimized hardware
fixture, following [the runner instructions](../../../../harness/device/README.md).
From the repository root:

```sh
python3 harness/device/trim_trace.py \
  build/servo-isr/after/benchmark.elf build/servo-isr/after/benchmark.pcs \
  build/servo-isr/after/benchmark.out build/device/append-repro
```

The retained prefix has **76,513 PCs**, including all setup before the first
marker so the modeled fetch state is unchanged. Its sole sample exactly matches
the original series: **77,458 modeled cycles**. A replay takes about **0.4 s** on
this host, instead of replaying all 256 inputs.

```sh
python3 harness/device/trace_calls.py \
  examples/servo-isr/after/.pio/build/m3/firmware.elf \
  --scope Append --scope-end Append+0x24c --calls 1 7 \
  --functions InRange InRange+0xae \
  --output build/device/append-repro/probe-hardware.json

python3 harness/count.py build/servo-isr/after/benchmark.elf - \
  build/device/append-repro/first.out --ws 1 \
  --pc-trace build/device/append-repro/first.pcs \
  --call-events build/device/append-repro/probe-model.json \
  --event-symbol Append --event-symbol Append+0x24c \
  --event-symbol InRange --event-symbol InRange+0xae \
  > build/device/append-repro/replayed.json

python3 harness/device/compare_events.py \
  build/device/append-repro/probe-hardware.json \
  build/device/append-repro/probe-model.json
```

There are six hardware breakpoint slots: two input markers, scope entry/return,
and two movable PCs. Omit `--functions` for the boundary-only baseline. The tool
counts calls inside the selected input and quits after the last selected return.

For unrelated absolute layouts, use common labels with different addresses:

```
hardware: --functions call=0x0800098e target=0x08000900
model:    --event-symbol call=0x2b9e --event-symbol target=0x2b10
```

The comparison refuses differing sample indices or event sequences. Check the
current disassemblies before reusing offsets or PCs: rebuilding with another
compiler or changing flags can move or replace instructions.
