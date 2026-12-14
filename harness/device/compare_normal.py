#!/usr/bin/env python3
"""Compare saved uninterrupted fixture timings with modeled per-input costs."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import statistics

from sweep import atomic_json


def normal_groups(run):
    if run.get('status') != 2 or run.get('exit_code') != 0:
        raise ValueError('normal capture did not pass its fixture audit')
    if run.get('overhead_subtracted') is not False:
        raise ValueError('expected raw normal timings with overhead_subtracted=false')
    cycles = run['cycles']
    if run['count'] != len(cycles) or not cycles:
        raise ValueError('normal sample count disagrees with its cycle array')
    if any(type(value) is not int or not 0 <= value <= 0xffffffff for value in cycles):
        raise ValueError('normal cycles must be unsigned 32-bit integers')
    groups, offset = {}, 0
    for group in run['groups']:
        name, count = group['name'], group['count']
        if name in groups or group['start'] != offset or count <= 0:
            raise ValueError('normal groups must be unique, contiguous, and nonempty')
        groups[name] = cycles[offset:offset+count]
        if len(groups[name]) != count:
            raise ValueError('normal group extends past its cycle array')
        offset += count
    if offset != len(cycles):
        raise ValueError('normal groups do not cover the cycle array')
    return groups


def compare(runs, model):
    if not runs:
        raise ValueError('provide at least one normal run')
    grouped = [normal_groups(run) for run in runs]
    clocks = {run['clock_hz'] for run in runs}
    if len(clocks) != 1:
        raise ValueError('normal runs have different core clocks')
    names = list(grouped[0])
    if any(list(groups) != names for groups in grouped) or set(model) != set(names):
        raise ValueError('hardware and model group names/order disagree')
    result = []
    for name in names:
        counts = [len(groups[name]) for groups in grouped]
        data = model[name]
        if len(set(counts)) != 1 or data['n'] != counts[0] or len(data['series']) != counts[0]:
            raise ValueError(f'{name}: hardware and model input counts disagree')
        inputs = []
        for index, series in enumerate(data['series']):
            if len(series) != 4 or not all(isinstance(v, (int, float)) and math.isfinite(v)
                                           for v in series):
                raise ValueError(f'{name}: invalid model series')
            _, low, point, high = series
            if not 0 <= low <= point <= high:
                raise ValueError(f'{name}: invalid model cost band')
            hardware = [groups[name][index] for groups in grouped]
            inputs.append(dict(input=index, instructions=series[0], hardware=hardware,
                hardware_median=statistics.median(hardware), model_low=low,
                model=point, model_high=high))
        hardware_mean = statistics.mean(row['hardware_median'] for row in inputs)
        model_mean = statistics.mean(row['model'] for row in inputs)
        result.append(dict(name=name, count=counts[0], hardware_mean=hardware_mean,
            model_mean=model_mean, error_percent=100*(model_mean/hardware_mean-1)
            if hardware_mean else None, inputs=inputs))
    return dict(runs=len(runs), clock_hz=runs[0]['clock_hz'], groups=result,
        semantics='median across normal repeats per input; raw hardware self-timing; '
                  'model marker boundaries differ; no fitted offset or overhead subtraction')


def markdown(report):
    lines = ['# Compare uninterrupted hardware timings with the model', '',
        report['semantics']+'.', '',
        'Positive error means the model is high relative to hardware.', '',
        '| Group | Inputs | Hardware mean | Model mean | Model error |',
        '|---|---:|---:|---:|---:|']
    for row in report['groups']:
        error = f"{row['error_percent']:+.2f}%" if row['error_percent'] is not None else 'n/a'
        lines.append(f"| {row['name']} | {row['count']} | {row['hardware_mean']:.2f} | "
                     f"{row['model_mean']:.2f} | {error} |")
    return '\n'.join(lines)+'\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--normal', type=Path, nargs='+', required=True,
                        help='normal-NNN.json files from capture_suite.py')
    parser.add_argument('--model', type=Path, required=True, help='QEMU benchmark.json')
    parser.add_argument('--output', type=Path, required=True, help='report directory')
    args = parser.parse_args()
    try:
        report = compare([json.loads(path.read_text()) for path in args.normal],
                         json.loads(args.model.read_text()))
    except (ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    report['sources'] = [dict(path=str(path.resolve()),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest()) for path in [*args.normal, args.model]]
    destinations = [args.output/'comparison.json', args.output/'comparison.md']
    if any(target.resolve() == source.resolve()
           for target in destinations for source in [*args.normal, args.model]):
        parser.error('report would overwrite an input')
    args.output.mkdir(parents=True, exist_ok=True)
    atomic_json(destinations[0], report)
    text = markdown(report)
    destinations[1].write_text(text)
    print(text, end='')
    print(f'Wrote {args.output}/comparison.md and comparison.json')


if __name__ == '__main__':
    main()
