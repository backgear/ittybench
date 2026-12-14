#!/usr/bin/env python3
"""Match breakpoint events to modeled events before comparing their cycle deltas."""
import argparse
import json
from pathlib import Path


def matched_events(hardware, model):
    if hardware['sample'] != model['sample']:
        raise ValueError('hardware and model sample indices differ')
    events = model['events']
    scope = hardware.get('scope')
    if scope:
        selected = set(hardware['calls'])
        call, active = -1, False
        filtered = []
        for event in events:
            name = event['name']
            if name == 'mark_begin':
                filtered.append(event)
            elif name == scope:
                call += 1
                active = call in selected
                if active:
                    filtered.append(dict(event, name=f'{name}#{call}'))
            elif active and name != 'mark_end':
                filtered.append(dict(event, name=f'{name}#{call}'))
            if name == hardware.get('scope_end'):
                active = False
        events = filtered
    if [e['name'] for e in hardware['events']] != [e['name'] for e in events]:
        raise ValueError('hardware and model event sequences differ')
    return list(zip(hardware['events'], events))


def render(hardware, model):
    pairs = matched_events(hardware, model)
    rows = ['| Event | Hardware | Model | HW − model | Interval Δ |',
            '|---|---:|---:|---:|---:|']
    previous = 0
    for h, m in pairs:
        delta = h['cycles'] - m['cycles']
        rows.append(f'| {h["name"]} | {h["cycles"]} | {m["cycles"]} | {delta:+} | {delta-previous:+} |')
        previous = delta
    return '\n'.join(rows) + '\n'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('hardware', type=Path)
    p.add_argument('model', type=Path)
    a = p.parse_args()
    print(render(json.loads(a.hardware.read_text()), json.loads(a.model.read_text())), end='')


if __name__ == '__main__':
    main()
