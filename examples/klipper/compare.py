#!/usr/bin/env python3
"""Summarize whole-path work, not firmware interrupt latency."""
import json
from pathlib import Path
import sys


def compare(build):
    print('# Klipper motion pipeline: Cortex-M3 and Cortex-M7\n')
    print('Modeled cycles per complete path; not hardware measurements. '
          'Both cores use Klipper-style software floating point.\n')
    print('| Path | Core | Steps (XYZ total) | Host C helpers | MCU full | MCU both-edge |')
    print('|---|---|---:|---:|---:|---:|')
    for arch in ('m3', 'm7'):
        folder = build/arch
        scenarios = json.loads((folder/'planner.json').read_text())
        counts = {kind: json.loads((folder/kind/'benchmark.json').read_text())
                  for kind in ('host', 'full', 'both-edge')}
        for s in scenarios:
            name = s['name']
            host = sum(counts['host'][name+'_'+phase]['cycles']['mean_est']
                       for phase in ('trapq', 'itersolve', 'compress_flush'))
            full, edge = [counts[kind][name+'_dispatch']['cycles']['mean_est']
                          for kind in ('full', 'both-edge')]
            print(f'| {name} | {arch} | {sum(s["steps"]):,} | {host:,.0f} | {full:,.0f} | {edge:,.0f} |')
    print('\nHost helpers include allocation and message encoding. '
          'MCU regions include the virtual-time driver, scheduler, and stepper callbacks; '
          'configuration and command queueing are outside the markers. '
          'M3 uses one modeled flash wait state and M7 uses three by default. '
          'See compiler.txt and each JSON for the actual flags and wait states.')


if __name__ == '__main__':
    compare(Path(sys.argv[1]))
