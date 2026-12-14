#!/usr/bin/env python3
"""Render measured/estimated/upper comparisons from saved board measurements."""
import argparse
import json
from pathlib import Path
from statistics import mean

from compare import POLICY, PROFILES
from compare_events import matched_events

ROOT = Path(__file__).resolve().parents[2]
RECORDS = ROOT/'docs/measurements'


def load(directory, name):
    return json.loads((directory/name).read_text())


def group_rows(directory, fixtures):
    rows = []
    for fixture in fixtures:
        hardware = load(directory, f'{fixture}.json')
        model = load(directory, f'{fixture}-model.json')
        if hardware.get('environment') in ('m4f', 'm4f_f446'):
            switches = hardware.get('compiler_switches', '')
            if '-mfloat-abi=hard' not in switches or '-mfpu=fpv4-sp-d16' not in switches:
                raise ValueError('saved M4F hardware record does not match the model float ABI')
        if set(hardware['groups']) != set(model):
            raise ValueError('hardware and model groups differ')
        for name, measured in hardware['groups'].items():
            samples = model[name]['series']
            if not measured or len(measured) != len(samples) or len(samples) != model[name]['n']:
                raise ValueError(f'{name}: sample counts differ')
            actual, point, upper = mean(measured), mean(s[2] for s in samples), mean(s[3] for s in samples)
            covered = sum(h <= s[3] for h, s in zip(measured, samples))
            rows.append(f'| {name} | {len(measured)} | {actual:,.1f} | {point:,.1f} | {upper:,.1f} '
                        f'| {100*(point-actual)/actual:+.2f}% | {covered}/{len(samples)} |')
    return rows


def intervals(hardware, model, start, end):
    found, entered = [], None
    for h, m in matched_events(hardware, model):
        if h['name'].split('#')[0] == start:
            entered = (h, m)
        elif h['name'].split('#')[0] == end and entered is not None:
            h0, m0 = entered
            found.append((h['cycles']-h0['cycles'], m['cycles']-m0['cycles'],
                          m['cycles_hi']-m0['cycles_hi']))
            entered = None
    if not found:
        raise ValueError(f'no matched intervals for {start}')
    return found


def spot_rows(directory):
    hardware = load(directory, 'after-spotcheck-hardware.json')
    model = load(directory, 'after-spotcheck-model.json')
    copy = intervals(hardware, model, 'CopyPlan', 'CopyPlan+0x3e')
    append = intervals(hardware, model, 'Append', 'Append+0x24c')
    inrange = intervals(load(directory, 'after-inrange-hardware.json'),
                        load(directory, 'after-inrange-model.json'), 'InRange', 'InRange+0xae')
    selected = [('CopyPlan, first call', copy[0]), ('CopyPlan, last call', copy[-1]),
                ('Append #1', append[1]), ('Append #7', append[7]),
                ('InRange, first call in Append #1', inrange[0])]
    return [f'| {name} | {actual:,} | {point:,} | {upper:,} | '
            f'{100*(point-actual)/actual:+.2f}% | {"yes" if actual <= upper else "no"} |'
            for name, (actual, point, upper) in selected]


def render_board(directory, project, board):
    profile = PROFILES[board]
    servo = project == 'servo-isr'
    fixtures = ['before', 'after'] if servo else ['drdro']
    text = [f'## {profile["label"]}', '', profile['conditions'], '',
            '| Region | N | Actual mean cycles | Estimated mean cycles | Estimated upper mean cycles | Point error | Samples ≤ upper |',
            '|---|---:|---:|---:|---:|---:|---:|', *group_rows(directory, fixtures), '',
            '| Region | Actual min–max cycles | Largest estimated upper, cycles |',
            '|---|---:|---:|']
    for fixture in fixtures:
        hardware = load(directory, f'{fixture}.json')
        model = load(directory, f'{fixture}-model.json')
        for name, measured in hardware['groups'].items():
            upper = max(s[3] for s in model[name]['series'])
            text.append(f'| {name} | {min(measured):,}–{max(measured):,} | {upper:,} |')
    if not servo and (directory/'drdro-probes').exists():
        text += ['', f'Movable-PC reports: [disabled](../../docs/measurements/{board}/drdro-probes/disabled/events.md)',
                 f'and [indexing](../../docs/measurements/{board}/drdro-probes/index-accelerate-cap/events.md).',
                 'These are intrusive diagnostic probes; the table above uses uninterrupted samples.']
    text += ['', 'GCC 12.3.1, `-Os`, no LTO. Interrupts and SysTick are disabled.',
             'DWT samples are read through ST-LINK/GDB; empty-marker cost is not subtracted.',
             'All fixture audits passed. Hardware and QEMU have separate startup/marker code.',
             ('Planner code runs from flash; setup and motion audits are untimed.' if servo else
              'The ISR runs from SRAM (`.RamFunc`) with fake peripherals. The synthetic 1 ms\n'
              'motion interval is an input, not the duration. Interrupt entry/exit is excluded.'), '',
             f'Raw samples, ELF hashes, GCC switches and model provenance: [record](../../docs/measurements/{board}/).', '']
    if servo and (directory/'after-spotcheck-model.json').exists():
        text += ['### Copy and Append spot checks', '',
                 'Input zero, entry to return instruction; the return itself is excluded.',
                 'There are no intermediate halts inside each recorded function interval.',
                 'Upper estimates sum the same per-PC high costs as the whole-region report.', '',
                 '| Interval | Actual cycles | Estimated cycles | Estimated upper cycles | Point error | Actual ≤ upper |',
                 '|---|---:|---:|---:|---:|---:|', *spot_rows(directory), '',
                 '`CopyPlan` is a word-copy loop, not libc `memcpy`. Its underestimate is evidence',
                 'for copy-heavy code, not a measured correction factor for every memcpy.',
                 'Load/store pipelining and loop fetch/refill approximations also contribute;',
                 'the missing bus model is a limitation, not a proved sole cause of this miss.',
                 'Append/InRange overestimates partly cancel the copy underestimate.', '',
                 'See the [Append investigation](../../docs/measurements/l152/append/) for the',
                 'selected calls and the limits of single-instruction debug intervals.', '']
    return '\n'.join(text)


def render(project, records=RECORDS):
    text = [f'# {project}: measured and estimated timing', '',
            'Compare workload cycles with the point estimate and estimated upper bound.',
            'Generated by `harness/device/validate.sh`; do not edit tables by hand.', '',
            '## Interpretation', '', POLICY, '',
            '`Point error = 100 × (estimate − actual) / actual`; positive means an overestimate.',
            'The upper mean averages per-input high estimates. It is not the largest upper',
            'estimate or a statistical bound on the population mean. Coverage compares each',
            'measurement with its own upper estimate. Observed min/max are workload spread',
            'in one run, not repeatability error or WCET. Keep either sign of error visible.', '']
    for board in PROFILES:
        directory = records/board
        if (directory/'drdro.json').exists():
            text += [render_board(directory, project, board)]
    if project == 'drdro-isr':
        text += ['## Mismatch investigation', '',
                 '[`MISMATCH.md`](MISMATCH.md) records the SRAM breakpoint support, F446 probes,',
                 'and the missing SRAM instruction-fetch cost in the old M3 model. A replay-only',
                 'candidate puts all 320 saved L152 samples inside the −10%..+1% window; it is',
                 '**not** the default model and does not change the tables above.', '']
    text += ['## Automated rerun', '',
             'With the matching board connected and no other OpenOCD session:', '',
             '```sh', '# L152 / Cortex-M3', './harness/device/validate.sh l152',
             '# F446 / Cortex-M4F, compared with the F411-style model',
             './harness/device/validate.sh f446', '```', '',
             'This standalone shell/Python tool needs no pi harness or model API. It',
             'rebuilds/uploads all three fixtures, drives GDB, reruns the counter model,',
             'and regenerates both example timing files and the root L152 summary. The L152',
             'run also repeats the planner function spot checks. Both boards collect disabled',
             'and indexing drDRO movable-PC reports. Failed audits or mismatched event',
             'sequences must pass before new tables are published.', '',
             'Use `--reuse-models` for fresh hardware measurements against saved model series',
             '(L152 also needs its model ELF/PC trace for spot checks), or `--render-only` to',
             'regenerate Markdown without touching hardware. Other boards’ records are preserved.', '',
             'M7 has no hardware measurements yet. Memory and conservative-cost caveats apply',
             'to every profile; L152/F446 errors are not calibration factors for other CPUs.',
             'See [`harness/TIMING.md`](../../harness/TIMING.md) for profile limits and',
             '[the runner instructions](../../harness/device/README.md) for manual operation.', '']
    return '\n'.join(text)


def summary_table(directory):
    rows = ['| Region | Measured mean cycles | Model mean (mean low–high) | Full band width | Mean inside band | Δ from model mean |',
            '|---|---:|---:|---:|---:|---:|']
    for fixture in ('before', 'after', 'drdro'):
        hardware = load(directory, f'{fixture}.json')
        model = load(directory, f'{fixture}-model.json')
        for name, measured in hardware['groups'].items():
            lo, point, hi = (mean(s[i] for s in model[name]['series']) for i in (1, 2, 3))
            actual = mean(measured)
            label = f'servo {fixture}' if fixture != 'drdro' else f'drDRO {name}'
            rows.append(f'| {label} | {actual:,.1f} | {point:,.1f} ({lo:,.1f}–{hi:,.1f}) '
                        f'| {100*(hi-lo)/point:.2f}% | {"yes" if lo <= actual <= hi else "no"} '
                        f'| {100*(actual-point)/point:+.2f}% |')
    return '\n'.join(rows)


def publish():
    reports = {project: render(project) for project in ('servo-isr', 'drdro-isr')}
    path = ROOT/'README.md'
    text = path.read_text()
    begin, end = '<!-- device-timings:start -->', '<!-- device-timings:end -->'
    head, remainder = text.split(begin)
    _, tail = remainder.split(end)
    updated = head + begin + '\n' + summary_table(RECORDS/'l152') + '\n' + end + tail
    for project, text in reports.items():
        (ROOT/'examples'/project/'TIMINGS.md').write_text(text)
    path.write_text(updated)


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()
    publish()
