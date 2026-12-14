#!/usr/bin/env python3
"""Print m7.MEANS: mean corrected step cycles per M7 cost class.

Reads a step_report.py report.json for an M7 board. Each modeled step's
hardware cost (median across repeated runs, after the report's breakpoint
subtraction) is charged to the class m7.classify assigns, less that class's
fixed register-count base. The mean, not the median, keeps the slow mode of
bimodal classes, so the sum of class means reproduces the measured total.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from m7 import classify, register_info  # noqa: E402


def fit(report):
    sums = defaultdict(lambda: [0, 0.0])
    previous_load = 0
    for row in report['rows']:
        mn, _, ops = row['assembly'].partition(' ')
        address, destination, *_ = register_info(mn, ops)
        dependency = bool(previous_load & address)
        previous_load = destination
        model = row['model']
        if model is None:
            continue
        key, base, _ = classify(mn, ops.strip(),
            model.get('taken', model.get('nonsequential_next', False)),
            model.get('load_use', dependency), model['in_it'])
        group = sums[key]
        group[0] += 1
        group[1] += statistics.median(row['corrected']) - base
    return {key: (n, total / n) for key, (n, total) in sorted(sums.items())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path, help='step_report.py report.json')
    args = parser.parse_args()
    report = json.loads(args.report.read_text())
    if report.get('model', {}).get('cpu') != 'm7':
        parser.error('report was not aligned with an M7 model log')
    for key, (n, value) in fit(report).items():
        print(f"    {key!r}: {value:.3f},{' ' * max(1, 24 - len(key))}# {n} visits")


if __name__ == '__main__':
    main()
