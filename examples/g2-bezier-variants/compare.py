#!/usr/bin/env python3
"""Summarize modeled costs, precision diagnostics and wall time for each build."""
import json
from pathlib import Path
import re
import sys

build = Path(sys.argv[1])
arches = sys.argv[2:] or ['m3', 'm7']
variants = ['original', 'shared-double', 'shared-float']
lines = ['# g2 Bezier initialization variants', '',
         'Cycles are model estimates, not hardware timings. All builds use -Os, no LTO,',
         'and the same measured inputs. Step arithmetic is unchanged.', '',
         '| CPU | Variant | Init mean cycles | Init speedup | Step mean cycles | Short audit max error (ppm ceiling) | Stress max error (ppm ceiling) | Stress states >200 ppm | Wall seconds |',
         '|---|---|---:|---:|---:|---:|---:|---:|---:|']
records = {}
details = []
for arch in arches:
    original_mean = None
    hashes = None
    for variant in variants:
        directory = build / arch / variant
        data = json.loads((directory / 'benchmark.json').read_text())
        manifest = json.loads((directory / 'source-manifest.json').read_text())
        if hashes is None:
            hashes = manifest['sha256']
        assert hashes == manifest['sha256'], 'g2 source changed during comparison'
        text = (directory / 'benchmark.out').read_text()
        assert '# Bezier audits passed:' in text
        measured = re.search(r'checked=(\d+) max-normalized-error-ppb-ceiling=(\d+)', text)
        assert measured and int(measured[1]) == 2056
        stress_text = (directory / 'stress.out').read_text()
        stress = [dict((k, int(v)) for k, v in re.findall(r'([\w-]+)=(\d+)', line))
                  for line in stress_text.splitlines() if line.startswith('# stress ')]
        assert len(stress) == 24
        assert all(row['nonfinite'] == 0 and row['checked'] == row['segments'] for row in stress)
        times = json.loads((directory / 'timings.json').read_text())
        def mean(phase):
            groups = [g for name, g in data.items() if name.startswith(phase + '-')]
            return sum(g['cycles']['mean_est'] * g['n'] for g in groups) / sum(g['n'] for g in groups)
        init, step = mean('init'), mean('step')
        if original_mean is None:
            original_mean = init
        record = {'init_mean_cycles': init, 'step_mean_cycles': step,
                  'init_speedup': original_mean / init,
                  'short_error_ppb_ceiling': int(measured[2]),
                  'stress_error_ppb_ceiling': max(row['max-error-ppb-ceiling'] for row in stress),
                  'stress_states_over_tolerance': sum(row['over-tolerance'] for row in stress),
                  'stress': stress, 'timings': times}
        records[f'{arch}/{variant}'] = record
        lines.append(f'| {arch} | {variant} | {init:,.1f} | {original_mean/init:.2f}x | {step:,.1f} | '
                     f'{int(measured[2])/1000:.3f} | {record["stress_error_ppb_ceiling"]/1000:.3f} | '
                     f'{record["stress_states_over_tolerance"]} | {times["total_seconds"]:.2f} |')
    details += ['', f'## {arch}: mean cycles by scenario', '',
              '| Region | Original | Shared double dv | Shared float dv + float literals |',
              '|---|---:|---:|---:|']
    for name in json.loads((build / arch / 'original' / 'benchmark.json').read_text()):
        values = [json.loads((build / arch / v / 'benchmark.json').read_text())[name]['cycles']['mean_est']
                  for v in variants]
        details.append('| ' + name + ' | ' + ' | '.join(f'{v:,.1f}' for v in values) + ' |')
lines += details
lines += ['', 'All selected runs check disassembly, finite differences and velocity endpoints.',
          'Short audits cover 2..128 segments; unmeasured stress audits cover 128/1024/4096',
          'segments and velocity endpoints from 0 through 1,000,000.125.',
          'Errors divide by max(1, abs(v0), abs(v1)); small velocities therefore use an',
          'absolute error floor, not relative error to their tiny velocity change.',
          'Error figures are ceilings rounded upward to 0.001 ppm, not exact maxima.',
          'Stress failures are reported, not silently treated as a pass.', '',
          'Flamegraphs: `<build>/<m3|m7>/<original|shared-double|shared-float>/flamegraph.html`.',
          'Full evidence and limitations are in the example README and each build directory.', '']
(build / 'comparison.json').write_text(json.dumps(records, indent=2) + '\n')
(build / 'comparison.md').write_text('\n'.join(lines))
print(f'Wrote {build}/comparison.md and comparison.json')
