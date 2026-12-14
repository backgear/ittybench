#!/usr/bin/env python3
"""Compare completed GDB interval pairs with a replayed QEMU instruction trace."""
import argparse
from bisect import bisect_right
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile

from sweep import atomic_json, code_symbols, parse_measurement


ROOT = Path(__file__).resolve().parents[2]
ALIASES = {'benchmark_main': 'main'}


def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def canonical(name):
    base, separator, offset = name.partition('+')
    return ALIASES.get(base, base) + (separator+offset if separator else '')


class Image:
    def __init__(self, path):
        self.path = Path(path).resolve()
        disassembly = subprocess.check_output(['arm-none-eabi-objdump', '-d', str(self.path)], text=True)
        nm = subprocess.check_output(['arm-none-eabi-nm', '-n', '--defined-only', str(self.path)], text=True)
        self.insns = {}
        for line in disassembly.splitlines():
            match = re.match(r'^\s*([0-9a-f]+):\s+((?:[0-9a-f]{4}\s+){1,2})(\S+)\s*(.*)', line)
            if match and not match[3].startswith('.'):
                self.insns[int(match[1], 16)] = dict(
                    mnemonic=match[3], operands=match[4], size=len(match[2].split())*2)
        self.symbols = code_symbols(nm, self.insns)
        self.starts = sorted(self.symbols)
        self.names = {canonical(name): pc for pc, names in self.symbols.items() for name in names}
        self.ranges = defaultdict(dict)
        for pc, instruction in self.insns.items():
            owner = self.owner(pc)
            if owner is not None:
                self.ranges[owner][pc-owner] = instruction

    def owner(self, pc):
        index = bisect_right(self.starts, pc)-1
        return self.starts[index] if index >= 0 else None

    def label(self, pc):
        owner = self.owner(pc)
        if owner is None:
            return f'{pc:#x}'
        name = self.symbols[owner][0]
        return name + (f'+0x{pc-owner:x}' if pc != owner else '')


def signature(instruction):
    """Ignore relocated branch addresses and PC-relative literal-pool placement."""
    mnemonic = instruction['mnemonic']
    operands = instruction['operands'].split('@', 1)[0].strip()
    operands = re.sub(r'\b[0-9a-f]+\s+<([^>]+)>',
                      lambda m: '<'+canonical(m[1])+'>', operands)
    operands = re.sub(r'\[pc,\s*#[^\]]+\]', '[pc, #literal]', operands)
    operands = re.sub(r'\s+', '', operands)
    return instruction['size'], mnemonic, operands


def local_target(instruction, owner, body):
    mnemonic = instruction['mnemonic'].split('.')[0]
    conditional = {'b'+condition for condition in 'eq ne cs hs cc lo mi pl vs vc hi ls ge lt gt le'.split()}
    if mnemonic not in {'b', 'bl', 'blx', 'cbz', 'cbnz'} | conditional:
        return None
    match = re.search(r'\b([0-9a-f]+)\s+<[^>]+>', instruction['operands'].split('@', 1)[0])
    target = int(match[1], 16)-owner if match else None
    return target if target in body else None


def align_function(hardware, model, howner, mowner):
    """Accept only mandatory, one-to-one matches in every optimal exact LCS."""
    hbody, mbody = hardware.ranges[howner], model.ranges[mowner]
    hpoints, mpoints = sorted(hbody), sorted(mbody)

    def token(instruction, owner, body):
        if local_target(instruction, owner, body) is not None:
            instruction = dict(instruction, operands=re.sub(
                r'\b[0-9a-f]+\s+<[^>]+>', '<local-target>', instruction['operands'].split('@', 1)[0]))
        return signature(instruction)

    hs = [token(hbody[p], howner, hbody) for p in hpoints]
    ms = [token(mbody[p], mowner, mbody) for p in mpoints]
    n, m = len(hs), len(ms)
    prefix = [[0]*(m+1) for _ in range(n+1)]
    suffix = [[0]*(m+1) for _ in range(n+1)]
    for i in range(n):
        for j in range(m):
            prefix[i+1][j+1] = (prefix[i][j]+1 if hs[i] == ms[j]
                                 else max(prefix[i][j+1], prefix[i+1][j]))
    for i in range(n-1, -1, -1):
        for j in range(m-1, -1, -1):
            suffix[i][j] = (suffix[i+1][j+1]+1 if hs[i] == ms[j]
                             else max(suffix[i+1][j], suffix[i][j+1]))
    length = prefix[n][m]
    hc, mc = defaultdict(list), defaultdict(list)
    for i in range(n):
        for j in range(m):
            if hs[i] == ms[j] and prefix[i][j]+1+suffix[i+1][j+1] == length:
                hc[i].append(j)
                mc[j].append(i)
    mandatory_h = [max(prefix[i][j]+suffix[i+1][j] for j in range(m+1)) < length for i in range(n)]
    mandatory_m = [max(prefix[i][j]+suffix[i][j+1] for i in range(n+1)) < length for j in range(m)]
    mapping = {hpoints[i]: mpoints[js[0]] for i, js in hc.items()
               if len(js) == 1 and len(mc[js[0]]) == 1 and mandatory_h[i] and mandatory_m[js[0]]}
    reasons = {p: 'instruction changed or has no unique mandatory alignment' for p in hpoints if p not in mapping}
    # Relocated local branches must still target corresponding instructions.
    # Iterate because removing an ambiguous branch can invalidate another target.
    while True:
        rejected = []
        for hp, mp in mapping.items():
            ht = local_target(hbody[hp], howner, hbody)
            mt = local_target(mbody[mp], mowner, mbody)
            if ht is not None or mt is not None:
                if ht is None or mt is None or mapping.get(ht) != mt:
                    rejected.append(hp)
        if not rejected:
            break
        for hp in rejected:
            del mapping[hp]
            reasons[hp] = 'local branch target has no corresponding instruction'
    return mapping, reasons


class Mapper:
    def __init__(self, hardware, model, begin, end):
        self.hardware, self.model = hardware, model
        self.boundaries = {begin: model.names['mark_begin'], end: model.names['mark_end']}
        self.alignments = {}
        self.cache = {}
        self._inverse = None
        self._trace_rows = None
        self._trace_positions = None

    def map(self, pc):
        if pc not in self.cache:
            self.cache[pc] = self._map(pc)
        return self.cache[pc]

    def _map(self, pc):
        if pc in self.boundaries:
            return self.boundaries[pc], None
        howner = self.hardware.owner(pc)
        if howner is None or pc not in self.hardware.insns:
            return None, f'no hardware instruction at {pc:#x}'
        if ('main' in self.hardware.symbols[howner]
                and any('benchmark_main' in names for names in self.hardware.symbols.values())):
            return None, 'device runtime main is not the modeled benchmark main'
        matches = {self.model.names[canonical(name)]
                   for name in self.hardware.symbols[howner] if canonical(name) in self.model.names}
        if len(matches) != 1:
            return None, f'no unique model symbol for {self.hardware.label(howner)}'
        mowner = matches.pop()
        key = howner, mowner
        if key not in self.alignments:
            self.alignments[key] = align_function(self.hardware, self.model, howner, mowner)
        mapping, reasons = self.alignments[key]
        offset = pc-howner
        if offset not in mapping:
            return None, f'{self.hardware.label(pc)}: {reasons.get(offset, "not an instruction boundary")}'
        return mowner+mapping[offset], None

    @property
    def inverse(self):
        if self._inverse is None:
            candidates = defaultdict(list)
            for pc in self.hardware.insns:
                mapped, error = self.map(pc)
                if not error:
                    candidates[mapped].append(pc)
            self._inverse = {pc: matches[0] for pc, matches in candidates.items() if len(matches) == 1}
        return self._inverse

    def validate_interval(self, rows, left, right):
        if self._trace_rows is not rows:
            self._trace_rows = rows
            self._trace_positions = defaultdict(list)
            for index, row in enumerate(rows):
                self._trace_positions[row['pc']].append(index)
        for index in range(left, right):
            current, following = rows[index], rows[index+1]
            a, b = self.inverse.get(current['pc']), self.inverse.get(following['pc'])
            if a is None or b is None:
                raise ValueError(f'interval traverses an unmapped instruction near execution row {index}')
            if current['kind'] == 'begin':
                continue  # Boundary bodies intentionally differ; hardware overhead remains visible.
            hi, mi = self.hardware.insns[a], self.model.insns[current['pc']]
            if following['pc'] == current['pc']+mi['size'] and b != a+hi['size']:
                raise ValueError(f'interval crosses changed sequential code near execution row {index}')
            if mi['mnemonic'].split('.')[0] in ('bl', 'blx'):
                return_pc = current['pc']+mi['size']
                positions = self._trace_positions[return_pc]
                position = bisect_right(positions, index)
                if position == len(positions) or positions[position] > right:
                    continue  # The return lies outside this measured interval.
                returned, error = self.map(a+hi['size'])
                if error or returned != return_pc:
                    raise ValueError(f'interval crosses a changed call return site at execution row {index}')


def read_committed(path, completed):
    """Read only the checkpointed prefix, even while the collector appends."""
    records = []
    if completed == 0:
        return records
    with Path(path).open() as stream:
        for line in stream:
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                if (not line.endswith('\n') and records
                        and records[-1]['batch'] == completed-1
                        and any(r['batch'] == completed-1
                                and (r.get('kind') == 'end' or r.get('role') == 'end') for r in records)):
                    break
                raise ValueError(f'{path}: malformed record before checkpoint boundary') from error
            if record['batch'] >= completed:
                break
            records.append(record)
    return records


def read_model_log(path, model, sample):
    with Path(path).open() as stream:
        metadata = json.loads(next(stream))
        rows = [json.loads(line) for line in stream]
    if (metadata.get('kind') != 'metadata' or metadata.get('sample') != sample
            or metadata.get('elf_sha256') != sha256(model.path)):
        raise ValueError('instruction-log sample or ELF hash does not match the requested model')
    if (not rows or rows[0]['kind'] != 'begin' or rows[-1]['kind'] != 'end'
            or rows[0]['pc'] != model.names['mark_begin'] or rows[-1]['pc'] != model.names['mark_end']):
        raise ValueError('model instruction log is not a completed input')
    total = 0
    for index, row in enumerate(rows):
        if (row['index'] != index or row['cycles'] != total or row['pc'] not in model.insns
                or row['size'] != model.insns[row['pc']]['size']
                or not 0 <= row['low'] <= row['estimated'] <= row['high']
                or (0 < index < len(rows)-1 and row['kind'] != 'instruction')):
            raise ValueError('model instruction log has an invalid PC, index, band, or cumulative estimate')
        total += row['estimated']
    return metadata, rows


def validate_run(collection, index, batch, records, placements, begin, end, done):
    if any(r['phase'] != batch['phase'] for r in [*records, *placements]):
        raise ValueError('log phase does not match the scheduled batch')
    starts = [r for r in records if r['kind'] == 'begin']
    ends = [r for r in records if r['kind'] == 'end']
    if len(starts) != 1 or len(ends) != 1 or starts[0]['pc'] != begin or ends[0]['pc'] != end:
        raise ValueError('run does not contain exactly one matching begin/end')
    expected = {(p['pc'], 'probe') for p in batch['points']} | {(end, 'end')}
    if len(batch['points']) < 5 and done not in {p['pc'] for p in batch['points']}:
        expected.add((done, 'guard'))
    actual = [(p['pc'], p['role']) for p in placements if p.get('event') == 'breakpoint']
    if set(actual) != expected or len(actual) != len(expected):
        raise ValueError('breakpoint manifest does not match the scheduled points')
    raw_path = collection/'gdb'/f'{index:06d}.log'
    try:
        raw = parse_measurement(raw_path.read_text())
    except RuntimeError as error:
        raise ValueError('raw GDB log has no completed input') from error
    saved = [r for r in records if r['kind'] in ('hit', 'end')]
    fields = ('kind', 'pc', 'origin', 'cyccnt', 'cycles')
    if [[r[k] for k in fields] for r in raw] != [[r[k] for k in fields] for r in saved]:
        raise ValueError('raw GDB log and results.jsonl disagree')
    if starts[0]['origin'] != starts[0]['cyccnt'] or starts[0]['cycles'] != 0:
        raise ValueError('inconsistent begin timestamp')
    origin = starts[0]['cyccnt']
    if any(r['origin'] != origin or r['cycles'] != ((r['cyccnt']-origin) & 0xffffffff)
           for r in saved):
        raise ValueError('inconsistent CYCCNT origin or subtraction')
    probe_pcs = {p['pc'] for p in batch['points']}
    if any(r['pc'] not in probe_pcs for r in saved if r['kind'] == 'hit'):
        raise ValueError('hit at an unscheduled PC')
    return ends[0]['cycles']


def compare_pair(pair, records, rows, mapper):
    start, end = pair['start'], pair['end']
    a, error = mapper.map(start)
    if error:
        raise ValueError(error)
    b, error = mapper.map(end)
    if error:
        raise ValueError(error)
    if a == b:
        raise ValueError('pair endpoints map to the same instruction')
    expected = [(index, row['pc']) for index, row in enumerate(rows) if row['pc'] in (a, b)]
    actual = [r for r in records if r['kind'] in ('hit', 'end') and r['pc'] in (start, end)]
    mapped = [a if r['pc'] == start else b for r in actual]
    if mapped != [pc for _, pc in expected]:
        mismatch = next((i for i, (x, y) in enumerate(zip(mapped, [pc for _, pc in expected])) if x != y),
                        min(len(mapped), len(expected)))
        raise ValueError(f'breakpoint path mismatch at hit {mismatch}: '
                         f'{len(actual)} hardware hits versus {len(expected)} model hits')
    prefix = {key: [0] for key in ('estimated', 'low', 'high')}
    for row in rows:
        for key in prefix:
            prefix[key].append(prefix[key][-1]+row[key])
    intervals = []
    for i in range(1, len(actual)):
        if actual[i-1]['pc'] == start and actual[i]['pc'] == end:
            left, right = expected[i-1][0], expected[i][0]
            mapper.validate_interval(rows, left, right)
            intervals.append(dict(start_index=left, end_index=right,
                occurrence=len(intervals), actual=(actual[i]['cyccnt']-actual[i-1]['cyccnt']) & 0xffffffff,
                **{key: prefix[key][right]-prefix[key][left] for key in prefix}))
    return intervals


def build_report(collection, plan, completed, records, placements, hardware, model, rows):
    by_run, by_placement = defaultdict(list), defaultdict(list)
    for record in records:
        by_run[record['batch']].append(record)
    for placement in placements:
        by_placement[placement['batch']].append(placement)
    mapper = Mapper(hardware, model, plan['begin'], plan['end'])
    groups, diagnostics, controls, runs, interval_records = {}, [], [], [], []
    for index, batch in enumerate(plan['batches'][:completed]):
        try:
            cycles = validate_run(collection, index, batch, by_run[index], by_placement[index],
                                  plan['begin'], plan['end'], plan['done'])
        except (ValueError, OSError) as error:
            diagnostics.append(dict(batch=index, phase=batch['phase'], error=str(error)))
            continue
        hits = sum(r['kind'] == 'hit' for r in by_run[index])
        runs.append(dict(batch=index, phase=batch['phase'], hits=hits, cycles=cycles,
                         pair_index=batch.get('pair_index'), repeat=batch.get('repeat')))
        if batch['phase'] == 'control':
            controls.append(dict(batch=index, cycles=cycles))
        for pair in batch.get('pairs', []):
            key = f"{batch['phase']}:{pair['start']:x}-{pair['end']:x}"
            label = hardware.label(pair['start'])+' → '+hardware.label(pair['end'])
            try:
                intervals = compare_pair(pair, by_run[index], rows, mapper)
            except ValueError as error:
                diagnostics.append(dict(batch=index, pair=label, phase=batch['phase'], error=str(error)))
                continue
            if not intervals:
                diagnostics.append(dict(batch=index, pair=label, phase=batch['phase'],
                                        error='no adjacent start → end hits in this input'))
                continue
            owner = hardware.owner(pair['end'])
            group = groups.setdefault(key, dict(id=key, label=label, phase=batch['phase'],
                symbol=hardware.symbols[owner][0] if owner is not None else '?',
                start_pc=pair['start'], end_pc=pair['end'], batches=[], intervals={}))
            group['batches'].append(index)
            for interval in intervals:
                interval_records.append(dict(batch=index, pair=key, repeat=batch.get('repeat'), **interval))
                location = interval['start_index'], interval['end_index']
                cell = group['intervals'].setdefault(location, dict(interval, actual_values=[], batches=[]))
                if any(cell[k] != interval[k] for k in ('estimated', 'low', 'high')):
                    raise ValueError('repeated model interval changed estimates')
                cell['actual_values'].append(interval['actual'])
                cell['batches'].append(index)
    for group in groups.values():
        cells = []
        previous_end = -1
        for _, cell in sorted(group['intervals'].items()):
            if cell['start_index'] < previous_end:
                raise ValueError('overlapping occurrences within a pairing column')
            previous_end = cell['end_index']
            cell.update(actual_min=min(cell['actual_values']), actual_max=max(cell['actual_values']),
                        actual_median=statistics.median(cell['actual_values']), n=len(cell['actual_values']))
            del cell['actual']
            cells.append(cell)
        group['intervals'] = cells
    display_rows = []
    for row in rows:
        device_pc = mapper.inverse.get(row['pc'])
        assembly = hardware.insns[device_pc] if device_pc is not None else None
        display_rows.append(dict(row, device_pc=device_pc,
            device_label=hardware.label(device_pc) if device_pc is not None else None,
            device_disassembly=(assembly['mnemonic']+' '+assembly['operands']).strip() if assembly else None))
    return dict(completed_batches=completed, planned_batches=len(plan['batches']),
                selection=plan['selection'], board=plan['board'], sample=plan['sample'],
                hardware_elf_sha256=sha256(hardware.path), model_elf_sha256=sha256(model.path),
                groups=list(groups.values()), rows=display_rows, controls=controls, runs=runs,
                diagnostics=diagnostics, intervals=interval_records)


def render_html(report):
    template = (Path(__file__).with_name('sweep_report.html')).read_text()
    # Data is an inert JSON script, but escape '<' so disassembly cannot close it.
    encoded = json.dumps(report, separators=(',', ':')).replace('<', '\\u003c').replace('&', '\\u0026')
    return template.replace('REPORT_DATA', encoded)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('collection', type=Path)
    parser.add_argument('--model-prefix', type=Path, help='use PREFIX.elf, PREFIX.pcs, and PREFIX.out')
    parser.add_argument('--model-elf', type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--pc-trace', type=Path, help='binary little-endian uint32 QEMU PCs')
    source.add_argument('--qemu-log', type=Path, help='QEMU -d exec,nochain, one instruction per TB')
    source.add_argument('--model-log', type=Path, help='existing count.py --instruction-log JSONL')
    parser.add_argument('--groups', type=Path, help='benchmark.out; required when replaying a QEMU trace')
    parser.add_argument('--cpu', choices=('m3', 'm4f', 'm7'))
    parser.add_argument('--ws', type=int, choices=range(8))
    parser.add_argument('--output', type=Path, required=True, help='report directory, outside the collection')
    args = parser.parse_args()
    if args.model_prefix:
        if any((args.model_elf, args.pc_trace, args.qemu_log, args.model_log, args.groups)):
            parser.error('--model-prefix cannot be mixed with explicit model input paths')
        args.model_elf = Path(str(args.model_prefix)+'.elf')
        args.pc_trace = Path(str(args.model_prefix)+'.pcs')
        args.groups = Path(str(args.model_prefix)+'.out')
    if not args.model_elf or not any((args.pc_trace, args.qemu_log, args.model_log)):
        parser.error('provide --model-prefix, or --model-elf and a trace/log input')
    collection, output = args.collection.resolve(), args.output.resolve()
    if output == collection or collection in output.parents:
        parser.error('write the report outside the live collection directory')
    if not args.model_log and not args.groups:
        parser.error('--groups benchmark.out is required for QEMU replay')
    # Read checkpoint first: a later plan can only contain more scheduled runs.
    completed = json.loads((collection/'checkpoint.json').read_text())['completed_batches']
    plan = json.loads((collection/'plan.json').read_text())
    if plan.get('format_version') != 2 or not 0 <= completed <= len(plan['batches']):
        parser.error('expected an overnight-format collection with a valid checkpoint')
    hardware_path = collection/'firmware.elf'
    if sha256(hardware_path) != plan['elf_sha256']:
        parser.error('hardware ELF snapshot hash does not match the plan')
    records = read_committed(collection/'results.jsonl', completed)
    placements = read_committed(collection/'breakpoints.jsonl', completed)
    output.mkdir(parents=True, exist_ok=True)
    # L431 uses the existing M4F model as a proxy, not calibrated L4 cache timing.
    cpu = args.cpu or {'f103': 'm3', 'l152': 'm3', 'l431': 'm4f', 'f446': 'm4f', 'h750': 'm7', 'h723': 'm7'}[plan['board']]
    ws = args.ws if args.ws is not None else {'f103': 0, 'l152': 1, 'l431': 4}.get(plan['board'], 3)
    model_log = args.model_log
    if not model_log:
        with tempfile.TemporaryDirectory(dir=output) as tmp:
            temporary = Path(tmp)/'instructions.jsonl'
            command = [sys.executable, ROOT/'harness/count.py', args.model_elf.resolve(),
                       args.qemu_log.resolve() if args.qemu_log else '-', args.groups.resolve(),
                       '--cpu', cpu, '--ws', str(ws), '--instruction-sample', str(plan['sample']),
                       '--instruction-log', temporary]
            if args.pc_trace:
                command += ['--pc-trace', args.pc_trace.resolve()]
            run = subprocess.run(command, check=True, text=True, stdout=subprocess.PIPE)
            temporary.replace(output/'model-instructions.jsonl')
            atomic_json(output/'model-summary.json', json.loads(run.stdout))
        model_log = output/'model-instructions.jsonl'
    hardware, model = Image(hardware_path), Image(args.model_elf)
    model_metadata, rows = read_model_log(model_log, model, plan['sample'])
    if args.model_log and (args.cpu is not None or args.ws is not None):
        if model_metadata['cpu'] != cpu or model_metadata['ws'] != ws:
            parser.error('--model-log CPU/wait states disagree with requested replay options')
    report = build_report(collection, plan, completed, records, placements, hardware, model, rows)
    report['model'] = model_metadata
    report['provenance'] = dict(collection=str(collection), model_log=str(Path(model_log).resolve()),
        model_log_sha256=sha256(model_log),
        code_sha256={name: sha256(ROOT/'harness'/name)
                     for name in ('count.py', 'm3.py', 'f411.py', 'm7.py', 'qemu_trace.py',
                                  'device/sweep_report.py', 'device/sweep_report.html')})
    for key in ('pc_trace', 'qemu_log', 'groups'):
        path = getattr(args, key)
        if path:
            report['provenance'][key] = dict(path=str(path.resolve()), sha256=sha256(path))
    atomic_json(output/'report.json', report)
    with (output/'intervals.jsonl.tmp').open('w') as stream:
        for interval in report['intervals']:
            stream.write(json.dumps(interval)+'\n')
    (output/'intervals.jsonl.tmp').replace(output/'intervals.jsonl')
    temporary_html = output/'index.html.tmp'
    temporary_html.write_text(render_html(report))
    temporary_html.replace(output/'index.html')
    print(f"{completed}/{len(plan['batches'])} completed runs; {len(report['groups'])} pairing columns; "
          f"{len(report['intervals'])} intervals; {len(report['diagnostics'])} diagnostics")
    print(f'Open {output}/index.html')


if __name__ == '__main__':
    main()
