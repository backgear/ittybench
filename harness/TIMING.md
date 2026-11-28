# Estimate STM32 costs from an instruction trace

## STM32F411 / Cortex-M4F

Select `QB_CPU=m4f` when building and collecting, and `--cpu m4f` when
replaying with `count.py`. This selects `stm32f411-estimate-v1`. M3 runs
retain the old model. The F411 model estimates execution costs, not elapsed
QEMU time or a real-time upper bound.

The old model assigned every unrecognized FPU instruction one cycle and
charged flash fetch costs even for RAM code. That hid expensive FP operations
and the System-bus cost of executing the firmware's RAM-resident ISR. The new
model gives FP instructions explicit cost bands and distinguishes flash from
SRAM. It does not multiply every instruction by an empirical correction factor.

## Instruction costs

The following are modeling choices in core cycles, not a claim that every
operation has the stated measured latency. `lo / estimate / hi` describe the
chosen band. The ordinary FP estimate includes a conservative allowance for
register transfers and dependent instruction chains; it is not a throughput
specification.

| Operation | lo / estimate / hi |
|---|---|
| FP divide, square root | 14 / 14 / 16 |
| FP multiply-accumulate, fused or unfused | 3 / 3 / 5 |
| FP add/subtract/multiply, compare, convert, move, status transfer | 1 / 2 / 3 |
| FP load/store | 2 / 2 / 3 |
| FP multiple load/store, push/pop (N 32-bit words) | N+1 / N+1 / N+2 |
| Integer multiply-accumulate and long multiply | 1 / 1 / 2 |

Other integer instructions retain the M3 rules, including operand-independent
integer division estimates. Conditional FP mnemonics use the same bands;
condition outcomes are not visible in the PC-only trace. Unknown instructions
still get the generic fallback. There is no dynamic FPU scoreboard, overlap
with integer work, operand tracing, denormal handling, or exception overhead.
In particular, the sum of these per-instruction estimates is not a cycle-accurate
pipeline simulation. Basic FP arithmetic can issue faster than this deliberately
conservative point estimate.

## Flash and SRAM

The reference hardware parameters are the Cortex-M4/FPU instruction descriptions
(Arm DDI 0439) and STM32F411 reference manual RM0383, Flash/ART accelerator:
128-bit flash lines, 64 instruction-cache lines, and 8 data-cache lines. The
model assumes instruction and data caches enabled and uses direct-mapped
replacement as a simple stand-in; it does not claim to reproduce ART replacement
or prefetch behavior. There is no speculative next-line prefetch.

- The default is **3 flash wait states**, appropriate to an F411 at 100 MHz
  with a 2.7–3.6 V supply. `QB_WS` overrides it; voltage and clock are not read
  from the ELF or simulated registers.
- Instruction flash hits add zero wait cycles. Each missed 16-byte line adds
  `WS` cycles. A Thumb instruction crossing a line boundary probes both lines.
- Resolved PC-relative loads (`ldr` and `vldr`) from flash use a separate
  8-line data cache with the same hit/miss rule. This models the literal pool
  location, not the pointer value stored there. Other dynamic data addresses
  are unavailable and are **not** included in data-cache counts.
- Instructions below `0x10000000` are treated as flash, including QEMU's
  zero-based image and STM32's `0x08000000` image. SRAM code in
  `0x20000000..0x3fffffff` adds one fetch cycle per newly visited 32-bit word.
  Consecutive 16-bit instructions in one word share that fetch. This is a
  simple System-bus fetch penalty, not a bus-arbitration simulation.
- Cache state starts cold at the beginning of the trace, not at every marker.
  Unmeasured startup, setup, and audits warm or evict cache entries too.

Each group reports mean I-cache hits/misses, literal D-cache hits/misses,
flash-stall cycles, and SRAM-fetch cycles. An I-cache hit is a line probe per
executed instruction, not one event per bus transaction. SRAM penalties are
included in total cycle costs but excluded from `mean_flash_stall`.

Flash waits, SRAM fetches, and instruction costs are serialized in this small
model. Bus overlap, ART prefetch, DMA, peripheral wait states, and contention
could change real costs in either direction. Cost bands share the same modeled
memory stalls; their upper ends are not WCET bounds. Compare DWT measurements
on the actual board before using the estimates for deadlines.

## STM32H723 / Cortex-M7 (one-off comparison profile)

Select `QB_CPU=m7` for Cortex-M7 with `fpv5-d16` hard float and QEMU's
`mps2-an500`; replay with `count.py --cpu m7`. This selects
`stm32h723-estimate-v1`. It is an H723-oriented what-if estimate, not an H723
peripheral emulator or a calibrated M7 pipeline model.

- Instruction and literal-data caches each have 32 KiB, four ways, and
  32-byte lines. Replacement uses LRU as a stand-in, not hardware-exact
  replacement. Cache state survives markers, as in the F411 model.
- Flash line misses cost `2 * (WS + 1)` core cycles, assuming a 550 MHz core
  and 275 MHz bus. Default `WS=3` is a modeling input, **not** a validated
  FLASH_ACR configuration for an H723 voltage/clock setting. Cached SRAM
  line misses cost eight serialized refill cycles. Hits add no wait cycles.
- QEMU's low code addresses are flash proxies. Instruction addresses in
  `0x20000000..0x3fffffff` are **cached AXI-SRAM proxies**. On a real H723,
  `0x20000000` is DTCM, not AXI SRAM: this portable fixture's addresses are
  logical model inputs, not a hardware linker map. Real AXI SRAM placement
  would use `0x24000000`. ITCM execution is not modeled by this profile.
- FP arithmetic/compare/convert/move costs use `1 / 3 / 5`, divide and square
  root `14 / 16 / 20`; FP memory operations retain the F411 bands. Branch
  refill uses `2 / 3 / 4`. These are serialized latency-like estimates,
  not measured timings or issue rates. They target the fixture's single-
  precision arithmetic; do not assume accurate double-precision timings.
- Dual issue, integer/FPU overlap, branch prediction, speculative prefetch,
  cache-maintenance operations, and contention are not modeled. Only resolved
  PC-relative flash literals contribute data-cache events. Data loads/stores
  otherwise retain generic instruction costs. Thus changing data placement
  does not simulate H723's full memory hierarchy.

The point of this profile is to inspect M7 code generation and the effect of
warm instruction caches without pretending that every SRAM instruction pays
an M4 System-bus fetch penalty. It does not predict the speedup of a board port.
Reported SRAM fetch cycles count modeled refill penalties rather than the
F411 profile's individual word-fetch penalties.

The plugin and Python replay implement identical cache rules. Tests compare
plugin collection, text tracing, and compact trace replay at several wait-state
settings, and check FP costs, cache conflicts, line crossings, and SRAM fetches.
