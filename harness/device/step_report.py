#!/usr/bin/env python3
"""Display raw single-step cycles and an explicit constant-overhead subtraction."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from sweep import atomic_json
from sweep_report import Image, Mapper, read_model_log, sha256


CONDITIONS = set('eq ne cs hs cc lo mi pl vs vc hi ls ge lt gt le'.split())


def is_call(mnemonic):
    base = mnemonic.split('.')[0]
    return base in ('bl', 'blx') or any(base == call+condition
                                       for call in ('bl', 'blx') for condition in CONDITIONS)


def function_times(stops, image):
    """Close observed call frames at their return PC, including tail calls."""
    stack, closed = [], []
    for index, (before, after) in enumerate(zip(stops, stops[1:])):
        pc, next_pc = before['pc'], after['pc']
        instruction = image.insns.get(pc)
        if not instruction:
            continue
        while stack and next_pc == stack[-1]['return_pc']:
            frame = stack.pop()
            frame.update(end_index=index+1, steps=index+1-frame['start_index'],
                         raw=(after['cyccnt']-frame['entry_counter']) & 0xffffffff)
            frame['exclusive_raw'] = frame['raw']-frame.pop('child_raw')
            frame['exclusive_steps'] = frame['steps']-frame.pop('child_steps')
            if stack:
                stack[-1]['child_raw'] += frame['raw']
                stack[-1]['child_steps'] += frame['steps']
            closed.append(frame)
        # A conditionally skipped call must not create a frame.
        # libgcc also uses BL to local normalization blocks that can return
        # straight to the outer caller. They are not new function invocations.
        call = (is_call(instruction['mnemonic']) and next_pc != pc+instruction['size']
                and next_pc in image.symbols)
        owner, target = image.owner(pc), image.owner(next_pc)
        base = instruction['mnemonic'].split('.')[0]
        tail = (not call and stack and owner != target
                and (base == 'b' or base in {'b'+c for c in CONDITIONS}
                     or (base == 'bx' and instruction['operands'].strip() != 'lr')))
        if call or tail:
            stack.append(dict(symbol=image.symbols[target][0] if target is not None else '?',
                start_index=index+1, entry_counter=after['cyccnt'],
                return_pc=pc+instruction['size'] if call else stack[-1]['return_pc'],
                tail=bool(tail), child_raw=0, child_steps=0))
    # Frames active before the begin marker and the unexecuted end marker have
    # no observed complete entry/return pair. Do not invent their durations.
    return closed


def validate_stops(stops, run, begin, end):
    if not stops or stops[0]['kind'] != 'begin' or stops[-1]['kind'] != 'end':
        raise ValueError(f'run {run} has no complete begin/end')
    if stops[0]['pc'] != begin or stops[-1]['pc'] != end:
        raise ValueError(f'run {run} boundary PCs disagree with its plan')
    origin = stops[0]['cyccnt']
    for index, stop in enumerate(stops):
        if stop['run'] != run or stop['index'] != index or stop['cycles'] != ((stop['cyccnt']-origin) & 0xffffffff):
            raise ValueError(f'run {run}: inconsistent stop index or timestamp')
        if index and (stop['previous_pc'] != stops[index-1]['pc']
                      or stop['step_cycles'] != ((stop['cyccnt']-stops[index-1]['cyccnt']) & 0xffffffff)):
            raise ValueError(f'run {run}: inconsistent step transition')


def build_report(traces, image, subtract, mapper=None, model_rows=None):
    run_ids = sorted(traces)
    traces = {run: traces[run] for run in run_ids}
    reference = traces[run_ids[0]]
    sequence = [r['pc'] for r in reference]
    for run, stops in traces.items():
        if [r['pc'] for r in stops] != sequence:
            raise ValueError(f'run {run} has a different PC sequence; select one --run rather than combining')
    display, cursor, aligned = [], 0, True
    expected = model_rows[:-1] if model_rows else []
    diagnostics = []
    for index, (before, after) in enumerate(zip(reference, reference[1:])):
        pc = before['pc']
        instruction = image.insns.get(pc)
        estimate = None
        model_index = None
        if mapper and aligned:
            mapped, reason = mapper.map(pc)
            if reason:
                diagnostics.append(dict(step=index, pc=pc, error=reason))
            elif cursor < len(expected) and mapped == expected[cursor]['pc']:
                row = expected[cursor]
                model_index = row['index']
                if row['kind'] == 'instruction':
                    estimate = {key: row[key] for key in (
                        'estimated', 'low', 'high', 'base_estimated', 'base_low', 'base_high',
                        'memory_stall', 'memory_stats', 'nonsequential_next', 'previous_ls', 'in_it',
                        'load_use', 'division_operands', 'division_bucket', 'division_calibrated') if key in row}
                cursor += 1
            else:
                diagnostics.append(dict(step=index, pc=pc, error='step path diverges from the model trace'))
                aligned = False
        values = [stops[index+1]['step_cycles'] for stops in traces.values()]
        owner = image.owner(pc)
        display.append(dict(index=index, model_index=model_index, pc=pc, next_pc=after['pc'],
            size=instruction['size'] if instruction else None,
            label=image.label(pc), symbol=image.symbols[owner][0] if owner is not None else '?',
            assembly=(instruction['mnemonic']+' '+instruction['operands']).strip() if instruction else '?',
            raw=values, corrected=[value-subtract for value in values], model=estimate))
    if mapper and cursor != len(expected):
        diagnostics.append(dict(error=f'only {cursor}/{len(expected)} model stops aligned'))
    frames = []
    for run, stops in traces.items():
        for frame in function_times(stops, image):
            body = display[frame['start_index']:frame['end_index']]
            frame['model_estimated'] = (sum(row['model']['estimated'] for row in body)
                                         if all(row['model'] is not None for row in body) else None)
            frame.update(run=run, corrected=frame['raw']-subtract*frame['steps'],
                         exclusive_corrected=frame['exclusive_raw']-subtract*frame['exclusive_steps'])
            frames.append(frame)
    totals = [dict(run=run, steps=len(stops)-1,
                   raw=sum(r['step_cycles'] for r in stops[1:]),
                   corrected=sum(r['step_cycles'] for r in stops[1:])-subtract*(len(stops)-1))
              for run, stops in traces.items()]
    return dict(subtract=subtract, runs=run_ids, rows=display, functions=frames,
                totals=totals, diagnostics=diagnostics,
                model_aligned=bool(mapper and aligned and cursor == len(expected)))


def render_html(report):
    template = Path(__file__).with_suffix('.html').read_text()
    return template.replace('REPORT_DATA', json.dumps(report, separators=(',', ':')).replace('<', '\\u003c'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('collection', type=Path)
    parser.add_argument('--subtract', type=float, default=0, help='optional cycles per step to subtract; default: raw')
    parser.add_argument('--run', type=int, help='one completed run; default combines matching completed runs')
    parser.add_argument('--model-elf', type=Path)
    parser.add_argument('--model-log', type=Path, help='count.py --instruction-log JSONL')
    parser.add_argument('--controls', type=Path, help='marker-only controls.json for this ELF and input')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    collection, output = args.collection.resolve(), args.output.resolve()
    if output == collection or collection in output.parents:
        parser.error('write the report outside the collection')
    if bool(args.model_elf) != bool(args.model_log):
        parser.error('provide both --model-elf and --model-log, or neither')
    plan = json.loads((collection/'plan.json').read_text())
    selected = ([args.run] if args.run is not None else list(range(plan['completed_runs'])))
    if not selected or any(run < 0 or run >= plan['completed_runs'] for run in selected):
        parser.error('no requested completed run is available')
    traces = {run: [] for run in selected}
    with (collection/'steps.jsonl').open() as stream:
        for line in stream:
            stop = json.loads(line)
            if stop['run'] >= plan['completed_runs']:
                break
            if stop['run'] in traces:
                traces[stop['run']].append(stop)
    for run, stops in traces.items():
        validate_stops(stops, run, plan['begin'], plan['end'])
    image = Image(collection/'firmware.elf')
    if sha256(image.path) != plan['elf_sha256']:
        parser.error('hardware snapshot hash disagrees with the plan')
    mapper, rows, model_metadata = None, None, None
    if args.model_elf:
        model = Image(args.model_elf)
        model_metadata, rows = read_model_log(args.model_log, model, plan['sample'])
        mapper = Mapper(image, model, plan['begin'], plan['end'])
    report = build_report(traces, image, args.subtract, mapper, rows)
    report.update(board=plan['board'], sample=plan['sample'], model=model_metadata,
                  hardware_elf_sha256=plan['elf_sha256'], collection=str(collection))
    if args.controls:
        controls = json.loads(args.controls.read_text())
        for key in ('board', 'sample', 'elf_sha256', 'begin', 'end'):
            if controls.get(key) != plan[key]:
                parser.error(f'marker controls disagree with capture: {key}')
        if not controls.get('runs'):
            parser.error('marker controls contain no runs')
        report['controls'] = controls
    output.mkdir(parents=True, exist_ok=True)
    atomic_json(output/'report.json', report)
    temporary = output/'index.html.tmp'
    temporary.write_text(render_html(report))
    temporary.replace(output/'index.html')
    for total in report['totals']:
        print(f"Run {total['run']}: {total['steps']} steps; {total['raw']} raw cycles; "
              f"{total['corrected']:g} after subtracting {args.subtract:g}/step")
    print(f"{len(report['functions'])} completed call frames; model path aligned: {report['model_aligned']}")
    print(f'Open {output}/index.html')


if __name__ == '__main__':
    main()
