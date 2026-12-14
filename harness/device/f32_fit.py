#!/usr/bin/env python3
"""Fit FP32 means from reset-separated hardware step captures."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import m7


def fit(collection, subtract=11):
    """Count each dynamic visit once, taking its median across matching runs."""
    values = defaultdict(list)
    fixtures = defaultdict(lambda: defaultdict(list))
    sources = []
    for path in sorted(collection.glob('*/sample-*/steps.tsv')):
        plan = json.loads((path.parent/'plan.json').read_text())
        if plan['status'] != 'complete':
            raise ValueError(f'incomplete capture: {path.parent}')
        if plan['board'] != 'h723':
            raise ValueError(f'expected H723 capture: {path.parent}')
        digest = hashlib.sha256((path.parent/'firmware.elf').read_bytes()).hexdigest()
        if digest != plan['elf_sha256']:
            raise ValueError(f'firmware hash differs: {path.parent}')
        runs = defaultdict(list)
        with path.open() as stream:
            for row in csv.DictReader(stream, delimiter='\t'):
                if row['raw_step_cycles'] and row['previous_instruction']:
                    runs[int(row['run'])].append(row)
        if len(runs) != plan['completed_runs'] or len({len(v) for v in runs.values()}) != 1:
            raise ValueError(f'incomplete repeated paths: {path.parent}')
        for rows in zip(*runs.values()):
            if len({(r['previous_pc'], r['previous_instruction']) for r in rows}) != 1:
                raise ValueError(f'repeated paths differ: {path.parent}')
            mn, _, ops = rows[0]['previous_instruction'].partition(' ')
            key, base, _ = m7.classify(mn, ops, False, False, False)
            if not key.startswith('fp.') or not key.endswith('.f32'):
                continue
            corrected = statistics.median(int(r['raw_step_cycles']) for r in rows)-subtract-base
            values[key].append(corrected)
            fixtures[key][path.parent.parent.name].append(corrected)
        sources.append(dict(path=str(path), elf_sha256=plan['elf_sha256'], sample=plan['sample']))
    if not sources:
        raise ValueError('no completed step captures')
    classes = {}
    for key, visits in sorted(values.items()):
        classes[key] = dict(visits=len(visits), mean=statistics.mean(visits),
            median=statistics.median(visits), minimum=min(visits), maximum=max(visits),
            histogram=dict(sorted(Counter(visits).items())),
            previous_mean=m7.mean(key), already_measured=key in m7.MEANS,
            fixtures={name: dict(visits=len(v),mean=statistics.mean(v))
                      for name,v in sorted(fixtures[key].items())})
    return dict(subtract=subtract, subtraction_is_assumed=True,
                weighting='one dynamic visit per selected input; median across resets',
                classes=classes, sources=sources)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('collection',type=Path)
    parser.add_argument('--subtract',type=float,default=11)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    data=fit(args.collection,args.subtract)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(data,indent=2)+'\n')
    for key,row in data['classes'].items():
        # These shared classes also cover FP64 programs; retain their H750 fit.
        if key not in ('fp.mov.f32', 'fp.status.f32'):
            print(f"    {key!r}: {row['mean']:.3f},  # {row['visits']} H723 visits")


if __name__=='__main__':
    main()
