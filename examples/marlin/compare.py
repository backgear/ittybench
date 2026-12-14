#!/usr/bin/env python3
"""Summarize modeled kernel costs; do not mistake them for board measurements."""
import json
from pathlib import Path
import sys
root = Path(sys.argv[1])
scenarios = ['long-cruise', 'short-triangle', 'xyz-e', 'low-rate', 'serpentine']
print('# Marlin STM32 arithmetic comparison\n')
print('Modeled cycles, not hardware measurements. M3 uses one flash wait state; M7 uses three.')
print('Scenario columns below are equal-weight means of five scenario means. Recalculate covers 12 blocks;')
print('pulse and schedule each cover one step event, with GPIO, pulse delays, and endstops omitted.\n')
print('| Core | Profile | Recalculate (12 blocks) | Profile (1 block) | Block load | Pulse | Schedule | Bézier eval |')
print('|---|---|---:|---:|---:|---:|---:|---:|')
summary = {}
for arch in ['m3', 'm7']:
    for mode in ['trapezoid', 's-curve']:
        v = root / arch / mode
        data = json.loads((v / 'benchmark.json').read_text())
        mean = lambda key: data[key]['cycles']['mean_est']
        values = {key: sum(mean(key+'-'+s) for s in scenarios)/len(scenarios)
                  for key in ['recalculate-12-blocks', 'profile', 'block-load', 'pulse', 'schedule']}
        values['bezier-eval'] = (mean('bezier-eval-up') + mean('bezier-eval-down'))/2
        summary[f'{arch}/{mode}'] = values
        print('| ' + arch + ' | ' + mode + ' | ' + ' | '.join(f'{x:,.1f}' for x in values.values()) + ' |')
print('\nThe standalone Bézier evaluator is measured in both builds, including the default build where')
print('the ISR does not use it. S-curve scheduling uses the same evaluator inside the block phase.')
print('\n## Shared rounded serpentine (55 moves)\n')
print('Same geometry as g2: six 6 mm straights, eight chords per half-circle, final 3 mm run;')
print('Marlin uses F800, 80 axis steps/mm, 1000 mm/s², and prepared 10 mm/s junction ceilings.')
print('Stream planning includes prepared-block copies, enqueue/recalculate, and mock retirement, not G-code or junction-limit calculation.\n')
print('| Core | Profile | Stream-plan 55 moves | Pulse / event | Schedule / event |')
print('|---|---|---:|---:|---:|')
for arch in ['m3', 'm7']:
    for mode in ['trapezoid', 's-curve']:
        data = json.loads((root / arch / mode / 'benchmark.json').read_text())
        values = {k: data[k]['cycles']['mean_est'] for k in ['stream-plan-serpentine', 'pulse-serpentine', 'schedule-serpentine']}
        summary[f'{arch}/{mode}']['serpentine'] = values
        print('| ' + arch + ' | ' + mode + ' | ' + ' | '.join(f'{x:,.1f}' for x in values.values()) + ' |')
print('\n## Per-build checks and wall times\n')
for arch in ['m3', 'm7']:
    for mode in ['trapezoid', 's-curve']:
        v = root / arch / mode
        times = json.loads((v / 'timings.json').read_text())
        audit = next(x for x in (v / 'benchmark.out').read_text().splitlines() if 'audits passed' in x)
        assert (v / 'benchmark.json').read_bytes() == (v / 'replayed.json').read_bytes()
        print(f'- `{arch}/{mode}`: {times["wall_seconds"]:.2f} s including build; {audit.removeprefix("# ")}; exact trace replay matched.')
        print(f'  Flamegraph: `{v / "flamegraph.html"}`')
(root / 'comparison.json').write_text(json.dumps(summary, indent=2)+'\n')
