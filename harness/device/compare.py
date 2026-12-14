#!/usr/bin/env python3
"""Compare matched workload samples, keeping model bands distinct from observed spread."""
import argparse
import json
from pathlib import Path
from statistics import mean


POLICY = '''Point estimates aim to err slightly high for highly variable instruction costs,
not to reproduce every operand-dependent latency or pipeline interaction. This
is an intent, not a guarantee that every instruction or region is overestimated.

None of the profiles models the load/store bus: generic instruction costs and
limited fetch/literal-cache proxies do not simulate data-bus arbitration,
address-dependent data wait states, bandwidth, or instruction/data contention.
Consequently `memcpy` and other copy loops may be underestimated. This can affect
the point estimate and the estimated upper bound, because both share the same
missing bus costs. The upper estimate is a model ceiling, not a measured bound,
statistical confidence limit, or WCET guarantee.'''


def rows(hardware, model):
    if set(hardware['groups']) != set(model):
        raise ValueError('hardware and model groups differ')
    result = []
    for name, measured in hardware['groups'].items():
        samples = model[name]['series']
        if not measured or len(samples) != len(measured) or len(samples) != model[name]['n']:
            raise ValueError(f'{name}: sample counts differ')
        lo, estimate, hi = (mean(s[i] for s in samples) for i in (1, 2, 3))
        actual = mean(measured)
        if not 0 <= lo <= estimate <= hi or not estimate or not actual:
            raise ValueError(f'{name}: invalid cycle band')
        width = 100 * (hi - lo) / estimate
        delta = 100 * (actual - estimate) / estimate
        error = 100 * abs(estimate - actual) / actual
        covered = sum(s[1] <= h <= s[3] for h, s in zip(measured, samples))
        result.append(f'| {name} | {actual:,.1f} ({min(measured):,}–{max(measured):,}) '
                      f'| {estimate:,.1f} ({lo:,.1f}–{hi:,.1f}) | {width:.2f}% '
                      f'| {"yes" if lo <= actual <= hi else "no"}; {covered}/{len(samples)} '
                      f'| {delta:+.2f}% | {"yes" if error <= 1 else "no"} |')
    return result


PROFILES = {
    'l152': dict(label='L152 / Cortex-M3', env='m3', cpu='m3', ws=1,
        conditions='STM32L152, HSI/PLL at 32 MHz, voltage range 1, one flash wait state,\n'
                   '64-bit flash access and prefetch enabled.'),
    'f446': dict(label='F446 / Cortex-M4F', env='m4f_f446', cpu='m4f', ws=3,
        conditions='STM32F446 (device ID 0x421, 512 KiB flash), HSI/PLL at 100 MHz,\n'
                   'voltage range 1, three flash wait states, prefetch and I/D caches enabled.\n'
                   'The comparison uses the F411-style M4F model, not a calibrated F446 model.'),
}


def render(directory, board='l152'):
    profile = PROFILES[board]
    passed = total = 0
    text = [f'## {profile["label"]} on-device validation', '',
            'These are measurements of the example workloads, not instruction microbenchmarks.', '',
            '| Region | Measured mean (min–max), cycles | Model mean (mean low–high), cycles | Band width | Mean inside; samples inside | Δ from model mean | Within 1% |',
            '|---|---:|---:|---:|---:|---:|---:|']
    for fixture in ('before', 'after', 'drdro'):
        hardware = json.loads((directory / f'{fixture}.json').read_text())
        model = json.loads((directory / f'{fixture}-model.json').read_text())
        text += rows(hardware, model)
        for name, measured in hardware['groups'].items():
            actual = mean(measured)
            estimate = mean(s[2] for s in model[name]['series'])
            passed += 100 * abs(estimate - actual) / actual <= 1
            total += 1
    text.insert(2, f'**{passed}/{total} regions meet the 1% mean-error target.**\n')
    text += ['', POLICY, '', profile['conditions'], 'GCC 12.3.1, `-Os`, no LTO.',
             'Interrupts are disabled. Code runs from flash except the drDRO `.RamFunc` ISR,',
             'which runs from SRAM. The board has no physical motion peripherals under test.', '',
             'The measured range is the minimum and maximum of the workload samples in one run,',
             'not repeated-run uncertainty or a WCET bound. Each servo variant has 256 inputs;',
             'each drDRO region has 64 calls. All existing audits passed.', '',
             'Model low/high are per-input cost estimates, not statistical confidence bounds.',
             'The table averages the lower and upper estimates separately so its band describes',
             'the mean, rather than mixing an easiest-input low with a hardest-input high.',
             '`Band width = 100 × (mean high − mean low) / model mean` (full width, not ±).',
             '`Δ = 100 × (measured mean − model mean) / model mean`.',
             '`Within 1%` requires `100 × abs(model mean − measured mean) / measured mean ≤ 1`.',
             'Sample coverage compares each hardware sample with its corresponding model band.', '',
             'We measure whole marked regions with their actual instruction ordering. We are',
             'not hammering one instruction to measure an isolated instruction cost: dependencies,',
             'branches, loads, flash fetches, and contention are interleaved as the workload runs.',
             'A model need not reproduce every pipeline or contention mechanism if it predicts',
             'these regions within 1%; that accuracy must be checked against measurements.',
             'Even a future pass would validate these examples and configurations, not all code.', '',
             'Hardware and QEMU use separate ELFs with the same compiler, optimization and fixture',
             'inputs, but different startup, marker instrumentation and flash layout. This is an',
             'end-to-end check, not a claim that every instruction address matches. QEMU uses the',
             f'existing {profile["cpu"]} model with `QB_WS={profile["ws"]}`. The load/store bus is not modeled.',
             'The raw empty-marker cost is recorded in each hardware JSON and is not subtracted;',
             'no fitted offsets or model parameters were used. Empty-marker timing is only a',
             'diagnostic: it does not isolate all wrapper overhead in a nonempty call.', '',
             'See [the runner instructions](../../../harness/device/README.md) to repeat the runs.',
             'Raw samples and model series are in this directory; ELF hashes, compiler comments',
             'and QEMU provenance are recorded alongside them.', '']
    return '\n'.join(text)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory', type=Path)
    p.add_argument('--output', type=Path)
    p.add_argument('--board', choices=PROFILES, default='l152')
    a = p.parse_args()
    text = render(a.directory, a.board)
    if a.output:
        a.output.write_text(text)
    else:
        print(text, end='')


if __name__ == '__main__':
    main()
