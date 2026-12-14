#!/usr/bin/env python3
"""Show raw timings and baseline-subtracted costs for the division repeat sweep."""
import argparse
import json
from pathlib import Path

REPEATS = (0, 1, 4)
PAIRS = ((1, 1), (255, 3), (65535, 7), (0xffffffff, 3))


def render(report):
    groups = {group['name']: group for group in report['groups']}
    samples = {}
    for repeats in REPEATS:
        rows = groups[f'division-repeat-{repeats}']['inputs']
        if len(rows) != len(PAIRS) or [row['input'] for row in rows] != list(range(len(PAIRS))):
            raise ValueError('division samples do not match the fixture')
        samples[repeats] = rows
    lines = ['# Division repeat scaling', '',
        'HW cycles are medians of uninterrupted runs. Raw captures remain unsubtracted.',
        'Zero repeats measures loop setup/exit and measurement overhead.',
        'Added/iteration = (HW cycles − zero-repeat cycles) / repeats.', '',
        '| Fixture | Sample | Numerator / denominator | Instructions | HW cycles | Model cycles | Added HW/iteration |',
        '|---|---:|---|---:|---:|---:|---:|']
    for repeats in REPEATS:
        if repeats:
            lines.append('| | | | | | | |')
        for index, (row, (numerator, denominator)) in enumerate(zip(samples[repeats], PAIRS)):
            hardware = row['hardware_median']
            baseline = samples[0][index]['hardware_median']
            average = f'{(hardware-baseline)/repeats:.3f}' if repeats else '—'
            label = f'division-repeat-{repeats}' if index == 0 else ''
            lines.append(f"| {label} | {index} | {numerator} / {denominator} | "
                         f"{row['instructions']} | {hardware:g} | {row['model']:.3f} | {average} |")
    lines += ['', 'Iteration costs include operand loads, division, result store, and loop control.', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('comparison', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    text = render(json.loads(args.comparison.read_text()))
    args.output.write_text(text)
    print(text, end='')


if __name__ == '__main__':
    main()
