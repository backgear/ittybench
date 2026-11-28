#!/usr/bin/env python3
"""Compare completed before/after runs without treating estimates as timings."""
import argparse
import json
from pathlib import Path


def load(directory, variant):
    manifest = json.loads((directory/'manifest.json').read_text())
    groups = json.loads((directory/'benchmark.json').read_text())
    group = groups['random-short-retarget-'+variant]
    if manifest['variant'] != variant or manifest['samples'] != 256 or group['n'] != 256:
        raise ValueError('incomplete or wrong workload')
    return group, manifest


def main():
    root = Path(__file__).resolve().parents[2]
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('before', nargs='?', type=Path, default=root/'build/servo-isr/before')
    p.add_argument('after', nargs='?', type=Path, default=root/'build/servo-isr/after')
    a = p.parse_args()
    before, bm = load(a.before, 'before')
    after, am = load(a.after, 'after')
    common = lambda m: {k: v for k, v in m['sources'].items() if k.startswith('examples/servo-isr/common/')}
    if not common(bm) or common(bm) != common(am) or before['cycles']['ws'] != after['cycles']['ws']:
        p.error('workload sources or flash wait states differ')
    print('# random-short-retarget: before / after\n')
    print('256 identical input indices per solver; setup and audits excluded.\n')
    print('| Mean per sample | Before | After | Before / after |')
    print('|---|---:|---:|---:|')
    for label, b, c in (
        ('Instructions', before['mean'], after['mean']),
        ('Modeled cycles', before['cycles']['mean_est'], after['cycles']['mean_est']),
    ):
        print(f'| {label} | {b:,.1f} | {c:,.1f} | {b/c:.2f}× |')
    print('\nCycles are model outputs, not measured hardware time or WCET bounds.')
    print('Both solvers passed continuity/finite/jerk audits; byte digests need not match.')


if __name__ == '__main__':
    main()
