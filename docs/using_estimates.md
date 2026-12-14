# Use estimates to plan ISR budgets

Use the model to judge whether an interrupt handler is getting cheaper and
whether it is likely to fit its time budget. **We aim to estimate slightly
high**, so the tool tends to leave room rather than encourage an overloaded
handler. That goal is generally met, although there are exceptions detailed
on the [per-architecture pages](cycle_model_comparison.md).

An ISR is an interrupt service routine. Its budget is the time available to
finish before the next deadline or before it delays other work too much.
The model helps investigate that budget; it does not establish a guaranteed
maximum execution time.

## Relative changes are often the more useful result

Relative estimates are reasonable when a change keeps roughly the same
instruction mix and execution conditions. Suppose a loop performs the same
work in 80 iterations instead of 100. With similar branches, dependencies,
and memory behavior, the estimated reduction is useful even if the model's
absolute cycle count is biased. Many of the same errors affect both versions
and can partly cancel in the comparison.

Changes that substantially alter the instruction mix give noisier, less
certain comparisons. Rewriting integer arithmetic as floating point, or
switching to an optimization level that unrolls all your loops, changes the
kinds of work the model must price. Check those larger changes on hardware.

## Prefer a slight overestimate, not a fitted correction

We want useful comparisons and a modest conservative bias for ISR planning,
not an arbitrarily inflated number. Too much overestimation can reject a good
implementation or send optimization effort to the wrong place. Underestimation
can hide a missed deadline. Both errors matter.

A good model change explains a mechanism and improves several measured paths.
Do not subtract the current headline error from every estimate, or choose a
global scale just to make one workload agree. A small overall error can hide
an overestimated arithmetic path and an underestimated memory-transfer path.
The per-core pages record current errors and the mechanisms under investigation.

The 2% model allowance is not a recommendation that 2% spare time is enough
for a real ISR.

## Measure the ISR, not the interrupt schedule

All benchmarks here run in isolation, with interrupts disabled during the
timed regions. The goal is to measure and estimate the ISR body, not to
predict a system's interrupt schedule. Validate that body with uninterrupted
runs and representative inputs, keeping the clock, flash settings, memory
placement, and compiler flags recorded.

Higher-priority interrupt load can introduce much larger effects. On cores
with restartable integer division, taking an interrupt can abandon an
in-progress divide.
The instruction restarts after the interrupt returns. Under extreme interrupt
loads, the same divide can be interrupted and restarted multiple times,
losing progress each time. Its completion time can then greatly exceed the
isolated instruction cost. We do not try to predict this repeated restart
penalty: preemption and competing interrupt work are outside these isolated
benchmarks and this model's scope.

The marked bodies also exclude hardware interrupt entry/exit and automatic
register stacking. Those are separate system-integration concerns, not costs
inferred from our isolated results.

Low, point, and high estimates describe model choices, not measured limits.
Debugger probes and stepping help locate discrepancies but disturb execution;
uninterrupted isolated measurements are the reference for the ISR body.

## Read the result alongside its profile

See the [cycle-model comparison](cycle_model_comparison.md) for hardware
capabilities and shared measurement rules, and the [M3](m3.md), [M4F](m4.md),
and [M7](m7.md) pages for current accuracy and investigation targets.
