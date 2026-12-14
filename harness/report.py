#!/usr/bin/env python3
"""Render trace-counter JSON as a reproducible, checked-in Markdown report."""
import argparse
import hashlib
import json
import math
from pathlib import Path

try:
    from .device.compare import POLICY
except ImportError:  # Standalone script invocation.
    from device.compare import POLICY


def render(groups, *, mhz=32, budget_ms=10, title='Cortex-M3 benchmark', provenance='', budget_match=None):
    if not groups or not math.isfinite(mhz) or mhz <= 0 or not math.isfinite(budget_ms) or budget_ms <= 0:
        raise ValueError('nonempty measurements, positive clock and budget required')
    rows, largest, matched = [], 0.0, 0
    for name, group in groups.items():
        if any(c in name for c in '|\n\r'):
            raise ValueError('group names must fit a Markdown table cell')
        samples = group['series']
        if not samples or len(samples) != group['n']:
            raise ValueError('incomplete sample series')
        for instructions, low, estimate, high in samples:
            if not all(math.isfinite(x) for x in (instructions, low, estimate, high)):
                raise ValueError('nonfinite counts')
            if instructions <= 0 or not 0 <= low <= estimate <= high:
                raise ValueError('invalid cycle band')
        low = min(s[1] for s in samples)
        high = max(s[3] for s in samples)
        mean = sum(s[2] for s in samples)/len(samples)
        milliseconds = high/(mhz*1000)
        if budget_match is None or budget_match in name:
            largest = max(largest, milliseconds)
            matched += 1
        rows.append(f'| {name} | {len(samples)} | {mean:,.1f} | {low:,}–{high:,} | {milliseconds:.4f} |')
    if not matched:
        raise ValueError('no regions match the budget comparison')
    waits = sorted({g['cycles']['ws'] for g in groups.values()})
    models = sorted({g['cycles'].get('model', 'cortex-m3') for g in groups.values()})
    memory = []
    if any('mean_icache_hits' in g['cycles'] for g in groups.values()):
        memory = ['', '## Modeled memory events (mean per marked call)', '',
                  '| Region | I hits | I misses | D hits | D misses | Flash stall cycles | SRAM fetch cycles |',
                  '|---|---:|---:|---:|---:|---:|---:|']
        for name, group in groups.items():
            c = group['cycles']
            values = [c.get('mean_' + k, 0) for k in
                      ('icache_hits', 'icache_misses', 'dcache_hits', 'dcache_misses',
                       'flash_stall', 'sram_fetch_cycles')]
            memory.append('| ' + name + ' | ' + ' | '.join(f'{v:.2f}' for v in values) + ' |')
        memory += ['', 'Cache events are estimates; D events cover resolved PC-relative flash literals only.',
                   'Cache state survives marker boundaries and includes unmeasured setup.']
    return '\n'.join([
        '# ' + title, '',
        f'Times use **{mhz:g} MHz** and modeled flash wait states **{waits}**.',
        'Wait states are a model parameter, not a change to hardware registers.', '',
        '**QEMU instruction trace with model(s) ' + ', '.join(models) + ', not hardware timing.**',
        'No interrupts, peripheral contention, or foreground scheduling delays are modeled.',
        'The upper column is the largest modeled sample, not a WCET guarantee.', '',
        POLICY, '',
        '| Region | Samples | Mean estimated cycles | Modeled cycle range | Largest upper estimate (ms) |',
        '|---|---:|---:|---:|---:|', *rows, *memory, '',
        ('Budget comparison: regions containing `' + budget_match + '`.' if budget_match else 'Budget comparison: all regions.'),
        f'Largest upper estimate across these cases: **{largest:.4f} ms**.',
        f'Compared with the **{budget_ms:g} ms** budget: **' +
        ('fits these modeled cases' if largest < budget_ms else 'does not fit') + '**.',
        'Calibrate against DWT measurements under the intended hardware load.', '',
        provenance.strip(), '',
    ])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('json', type=Path)
    p.add_argument('--mhz', type=float, default=32)
    p.add_argument('--budget-ms', type=float, default=10)
    p.add_argument('--budget-match', help='compare only region names containing this string')
    p.add_argument('--title', default='Cortex-M3 benchmark')
    p.add_argument('--elf', type=Path)
    p.add_argument('--compiler', default='not recorded')
    p.add_argument('--revision', help='source revision used for the benchmark')
    p.add_argument('--output', type=Path)
    a = p.parse_args()
    provenance = f'Compiler: `{a.compiler}`. No LTO.\n\n'
    if a.revision:
        provenance += f'Source revision: `{a.revision}`.\n\n'
    provenance += f'Input JSON SHA-256: `{hashlib.sha256(a.json.read_bytes()).hexdigest()}`.'
    if a.elf:
        provenance += f'\n\nELF SHA-256: `{hashlib.sha256(a.elf.read_bytes()).hexdigest()}`.'
    text = render(json.loads(a.json.read_text()), mhz=a.mhz, budget_ms=a.budget_ms,
                  title=a.title, provenance=provenance, budget_match=a.budget_match)
    if a.output:
        a.output.parent.mkdir(parents=True, exist_ok=True)
        a.output.write_text(text)
    else:
        print(text, end='')


if __name__ == '__main__':
    main()
