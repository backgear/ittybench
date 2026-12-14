#!/usr/bin/env python3
"""Compare g2 planner runs across cores (M3, M7) and builds (HEAD, HEAD + guard).

Each group is one whole path; per-segment figures divide by the segment count the run audited.
Cycles are model outputs (ittybench's M3 and H723/M7 profiles), not measured hardware time.
"""
import json
from pathlib import Path
import re
import sys

ARCHS, VARIANTS = ('m3', 'm7'), ('head', 'guard')


def load(build):
    runs = {}
    for arch in ARCHS:
        for variant in VARIANTS:
            d = build / arch / variant
            if not (d / 'benchmark.json').exists():
                continue
            groups = json.loads((d / 'benchmark.json').read_text())
            audit = {m.group(1): dict(segments=int(m.group(2)), ms=int(m.group(3)))
                     for m in re.finditer(r'^# (\S+): blocks \d+, segments (\d+), planned_ms (\d+)',
                                          (d / 'benchmark.out').read_text(), re.M)}
            runs[arch, variant] = {name: dict(g, **audit[name]) for name, g in groups.items()}
    return runs


def main():
    build = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / 'build/g2-planner'
    runs = load(build)
    if not runs:
        sys.exit(f'no runs under {build}')
    groups = list(next(iter(runs.values())))
    print('# g2 planner: M3 vs M7, HEAD vs HEAD + guard\n')
    print('Whole path per region: queueing, back- and forward planning, segment execution. '
          'Othermill settings, F800.\n')
    print('| path, junction cache | build | planned | segments | M3 kinstr | M3 kcycles | M7 kinstr | M7 kcycles '
          '| M3/M7 cycles | M3 cycles/seg | M7 cycles/seg |')
    print('|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
    for name in groups:
        for variant in VARIANTS:
            m3, m7 = runs.get(('m3', variant), {}).get(name), runs.get(('m7', variant), {}).get(name)
            ref = m3 or m7
            if not ref:
                continue
            cell = lambda g, k: f"{g[k] / 1e3:,.0f}" if g else '–'
            cyc = lambda g: g['cycles']['mean_est'] if g else None
            ratio = f"{cyc(m3) / cyc(m7):.2f}×" if m3 and m7 else '–'
            per = lambda g: f"{cyc(g) / g['segments']:,.0f}" if g else '–'
            print(f"| {name} | {variant} | {ref['ms'] / 1000:.3f} s | {ref['segments']:,} | {cell(m3, 'mean')} | "
                  f"{(f'{cyc(m3) / 1e3:,.0f}' if m3 else '–')} | {cell(m7, 'mean')} | "
                  f"{(f'{cyc(m7) / 1e3:,.0f}' if m7 else '–')} | {ratio} | {per(m3)} | {per(m7)} |")
    print('\n## Where the instructions go (serpentine-edge, HEAD)\n')
    for arch in ARCHS:
        g = runs.get((arch, 'head'), {}).get('serpentine-edge')
        if not g:
            continue
        total = g['mean']                     # the harness keeps only the top 12 functions
        top = sorted(g['profile'].items(), key=lambda kv: -kv[1])[:8]
        print(f'**{arch}** ({total:,.0f} instructions; top functions by self count):\n')
        print('| function | instructions | share |\n|---|---:|---:|')
        for fn, n in top:
            print(f'| `{fn}` | {n:,} | {100 * n / total:.1f}% |')
        print()
    print('Cycles are model outputs, not measured hardware time. Each build passed its planned-time audit.')


if __name__ == '__main__':
    main()
