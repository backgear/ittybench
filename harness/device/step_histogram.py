#!/usr/bin/env python3
"""Compare assumed-corrected step histograms with replayed model cost bands."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
from statistics import median

from step_report import CONDITIONS, is_call
from sweep import atomic_json
from sweep_report import sha256


def mnemonic(assembly):
    # Preserve precision and condition suffixes; merge only Thumb width suffixes.
    return re.sub(r'\.(?:w|n)(?=\.|$)', '', assembly.split()[0])


def register_list(assembly):
    match = re.search(r'\{([^}]+)\}', assembly)
    if not match:
        return None
    count, words, pc = 0, 0, False
    for token in match[1].split(','):
        token = token.strip()
        span = re.fullmatch(r'([rsd])(\d+)-\1(\d+)', token)
        n = int(span[3])-int(span[2])+1 if span else 1
        count += n
        words += n*(2 if token.startswith('d') else 1)
        pc |= token == 'pc'
    bank = 'D' if match[1].strip().startswith('d') else 'S' if match[1].strip().startswith('s') else 'GPR'
    return dict(count=count, words=words, pc=pc, bank=bank)


def variant(row):
    mn = mnemonic(row['assembly'])
    base = mn.split('.')[0]
    detail = []
    registers = register_list(row['assembly'])
    if registers:
        if registers['bank'] == 'GPR':
            detail.append(f"{registers['count']} GPR, {'includes PC' if registers['pc'] else 'no PC'}")
        else:
            detail.append(f"{registers['count']} {registers['bank']} registers / {registers['words']} words")
    elif mn.startswith('vmov'):
        operands = row['assembly'].split(None, 1)[1].split('@')[0]
        shape = ','.join('r' if re.fullmatch(r'r\d+|ip|lr|sl|fp|sp|pc', p.strip())
                         else 'd' if p.strip().startswith('d') else 's' if p.strip().startswith('s')
                         else '#' for p in operands.split(','))
        detail.append(shape)
    branch = base in {'b', 'bx', 'cbz', 'cbnz'} | {'b'+c for c in CONDITIONS} or is_call(mn)
    if branch:
        target = re.search(r'\b([0-9a-f]+)\s+<', row['assembly'].split('@')[0])
        sequential = row['pc']+row['size'] if row.get('size') else None
        if row['next_pc'] == sequential:
            detail.append('fall-through')
        elif not target or row['next_pc'] == int(target[1], 16):
            detail.append('taken')
        else:
            detail.append('other / IT transition')
    model = row['model']
    if model:
        if model.get('in_it'):
            detail.append('IT block; predicate unknown')
        if base.startswith(('ldr', 'str')) and base not in ('ldrd', 'strd'):
            detail.append('after load/store' if model.get('previous_ls') else 'other predecessor')
    else:
        detail.append('no model cost')
    return mn+(' · '+', '.join(detail) if detail else '')


def histogram(values):
    return [dict(cycles=value, visits=count) for value, count in sorted(Counter(values).items())]


def bounds(values):
    return [min(values), max(values)] if values else None


def summarize(label, rows, subtract):
    # Repeating one deterministic path is not three independent input visits.
    corrected = [median(row['raw'])-subtract for row in rows]
    hist = histogram(corrected)
    most = max(bin_['visits'] for bin_ in hist)
    matched = [row for row in rows if row['model'] is not None]
    base = [row for row in matched if 'base_estimated' in row['model']]
    result = dict(label=label, mnemonic=mnemonic(rows[0]['assembly']), visits=len(rows),
                  sites=len({row['pc'] for row in rows}), modeled_visits=len(matched),
                  histogram=hist, modes=[bin_['cycles'] for bin_ in hist if bin_['visits'] == most],
                  mode_share=most/len(rows), range=bounds([v-subtract for row in rows for v in row['raw']]),
                  step_indices=[row['index'] for row in rows])
    for prefix, subset, point, lo, hi in [
            ('base', base, 'base_estimated', 'base_low', 'base_high'),
            ('replay', matched, 'estimated', 'low', 'high')]:
        models = [row['model'] for row in subset]
        differences = [median(row['raw'])-subtract-row['model'][point] for row in subset]
        result[prefix] = dict(visits=len(subset),
            point_range=bounds([model[point] for model in models]),
            point_histogram=histogram([model[point] for model in models]),
            band=bounds([model[key] for model in models for key in (lo, hi)]),
            median_difference=median(differences) if differences else None,
            below=sum(median(row['raw'])-subtract < row['model'][lo] for row in subset),
            above=sum(median(row['raw'])-subtract > row['model'][hi] for row in subset))
    result['memory'] = histogram([row['model']['memory_stall'] for row in base])
    return result


def build_histograms(source, subtract=None):
    subtract = source['subtract'] if subtract is None else subtract
    if not source['rows']:
        raise ValueError('empty step report')
    if any(row['model'] is not None and 'base_estimated' not in row['model'] for row in source['rows']):
        raise ValueError('model log lacks base costs; replay count.py and regenerate the step report')
    groups = {view: defaultdict(list) for view in ('mnemonic', 'variant', 'memory', 'site')}
    for row in source['rows']:
        mn = mnemonic(row['assembly'])
        model = row['model']
        labels = dict(mnemonic=mn, variant=variant(row),
            memory=mn+(' · model memory +'+str(model['memory_stall']) if model else ' · no model cost'),
            site=f"{mn} · 0x{row['pc']:x} {row['label']} · {row['assembly']}")
        for view, label in labels.items():
            groups[view][label].append(row)
    return dict(subtract=subtract, runs=source['runs'], model=source['model'],
                board=source.get('board'), sample=source.get('sample'),
                hardware_elf_sha256=source['hardware_elf_sha256'],
                visits=len(source['rows']), modeled_visits=sum(row['model'] is not None for row in source['rows']),
                repeat_deltas_identical=all(len(set(row['raw'])) == 1 for row in source['rows']),
                groups={view: [summarize(label, rows, subtract) for label, rows in sorted(items.items())]
                        for view, items in groups.items()})


def fmt(value):
    return f'{value:g}'


def span(values):
    return '—' if values is None else fmt(values[0]) if values[0] == values[1] else f'{fmt(values[0])}–{fmt(values[1])}'


def bins(hist):
    return ', '.join(f"{fmt(bin_['cycles'])}:{bin_['visits']}" for bin_ in hist)


def model_text(group, key):
    model = group[key]
    return f"{span(model['point_range'])} [{span(model['band'])}]" if model['visits'] else '—'


def markdown(report):
    text = ['# Compare stepped instruction costs with the model', '',
        f"Hardware costs subtract **{fmt(report['subtract'])} cycles per step**, without clamping.",
        'This is an assumed correction, not a calibration or uninterrupted timing.',
        'No global rescaling is applied. The existing model is a proxy, not a calibration.', '',
        'Each histogram counts one dynamic visit using the median across matching runs.',
        'Ranges include every repeat. Mode share is the frequency of each modal value.',
        'Model base bands exclude added memory/fetch penalties; replay bands include them.',
        'Below/above counts compare each visit with its own band, not the aggregate envelope.',
        'IT predicate outcomes are unknown. Different operands and execution contexts can share a mnemonic.',
        'Sparse groups do not establish a complete architectural timing range.', '']
    for view in ('mnemonic', 'variant'):
        text += [f'## {view.title()}', '',
            '| Mnemonic / variant | Visits | Mode (share each) | Observed range | Histogram cycles:visits | Model base point [band] | Replay point [band] | Below/above base |',
            '|---|---:|---|---|---|---|---|---|']
        for group in report['groups'][view]:
            modes = ','.join(fmt(value) for value in group['modes'])
            text.append(f"| {group['label']} | {group['visits']} | {modes} ({group['mode_share']:.1%}) "
                f"| {span(group['range'])} | {bins(group['histogram'])} "
                f"| {model_text(group, 'base')} | {model_text(group, 'replay')} "
                f"| {group['base']['below']}/{group['base']['above']} of {group['base']['visits']} |")
        text.append('')
    text += ['The HTML, JSON, and CSV also contain per-site and model-memory-penalty splits.', '']
    return '\n'.join(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path, help='step_report.py report.json with base model cost fields')
    parser.add_argument('--subtract', type=float, help='override the report correction')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    source = json.loads(args.report.read_text())
    report = build_histograms(source, args.subtract)
    report.update(source=str(args.report.resolve()), source_sha256=sha256(args.report))
    output = args.output.resolve()
    if output == args.report.resolve().parent:
        parser.error('use a separate output directory; do not overwrite the input report')
    output.mkdir(parents=True, exist_ok=True)
    atomic_json(output/'histograms.json', report)
    (output/'histograms.md').write_text(markdown(report))
    with (output/'histograms.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['view', 'label', 'visits', 'static_sites', 'modes', 'mode_share',
                         'hardware_minus_overhead_range', 'histogram_cycles_visits',
                         'model_base_point_band', 'model_memory_histogram', 'model_replay_point_band',
                         'below_base', 'above_base', 'modeled_visits', 'median_difference_from_base'])
        for view, groups in report['groups'].items():
            for group in groups:
                writer.writerow([view, group['label'], group['visits'], group['sites'],
                    ','.join(fmt(value) for value in group['modes']), group['mode_share'],
                    span(group['range']), bins(group['histogram']), model_text(group, 'base'),
                    bins(group['memory']), model_text(group, 'replay'), group['base']['below'],
                    group['base']['above'], group['base']['visits'], group['base']['median_difference']])
    template = Path(__file__).with_suffix('.html').read_text()
    (output/'index.html').write_text(template.replace('REPORT_DATA',
        json.dumps(report, separators=(',', ':')).replace('<', '\\u003c')))
    print(f"{report['visits']} visits; {report['modeled_visits']} modeled; "
          f"{len(report['groups']['mnemonic'])} mnemonics; "
          f"{len(report['groups']['variant'])} operand/context variants")
    print(f'Open {output}/index.html')


if __name__ == '__main__':
    main()
