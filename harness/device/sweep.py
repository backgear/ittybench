#!/usr/bin/env python3
"""Log every breakpoint hit in a fixed symbol-then-instruction sweep."""
import argparse
from bisect import bisect_left, bisect_right
from collections import deque
from itertools import groupby
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time


BOARDS = {
    'f103': ('target/stm32f1x.cfg', 0x410, 0xe0042000),
    'l152': ('target/stm32l1.cfg', 0x437, 0xe0042000),
    'l431': ('target/stm32l4x.cfg', 0x435, 0xe0042000),
    'f446': ('target/stm32f4x.cfg', 0x421, 0xe0042000),
    'h750': ('target/stm32h7x.cfg', 0x450, 0x5c001000),
    'h723': ('target/stm32h7x.cfg', 0x483, 0x5c001000),
}


def dap_id(value):
    result = int(value, 0)
    if not 0 <= result <= 0xffffffff:
        raise ValueError('DAP ID must be unsigned 32-bit')
    return result


def openocd_command(board, override=None):
    command = ['openocd', '-f', 'interface/stlink.cfg']
    if override is not None:
        command += ['-c', f'set CPUTAPID {override:#x}']
    return command + ['-f', BOARDS[board][0], '-c', 'reset_config none']


def instructions(disassembly):
    """Use decoded instruction boundaries, not byte offsets (Thumb is variable width)."""
    addresses = []
    for line in disassembly.splitlines():
        match = re.match(r'^\s*([0-9a-fA-F]+):\s+(?:[0-9a-fA-F]{4}\s+){1,2}([^\s]+)', line)
        if match and not match[2].startswith('.'):
            addresses.append(int(match[1], 16))
    return sorted(set(addresses))


def code_symbols(nm_output, addresses):
    decoded = set(addresses)
    symbols = {}
    for line in nm_output.splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[1] in 'tTwW':
            address = int(fields[0], 16) & ~1
            if address in decoded:
                symbols.setdefault(address, []).append(fields[2])
    return {pc: sorted(names) for pc, names in sorted(symbols.items())}


def make_plan(addresses, symbols, end, coarse_points=4):
    # The control gives a whole-region timestamp before any detailed results.
    plan = [dict(phase='control', pc=end, names=symbols.get(end, []))]
    seen = {end}
    for pc, names in sorted(symbols.items()):
        if pc not in seen:
            plan.append(dict(phase='symbols', pc=pc, names=names))
            seen.add(pc)
    # Function lengths choose only the initial density. Sample the flat list;
    # do not restart the grid at function boundaries.
    starts = sorted({0, *(bisect_left(addresses, pc) for pc in symbols)})
    longest = max((stop-start for start, stop in
                   zip(starts, [*starts[1:], len(addresses)])), default=0)
    target = max(1, longest//coarse_points)
    stride = 1 << (target.bit_length()-1)
    while stride:
        for pc in addresses[::stride]:
            if pc not in seen:
                plan.append(dict(phase=f'instructions/{stride}', pc=pc,
                                 names=[], stride=stride))
                seen.add(pc)
        stride //= 2
    return plan


def select_interiors(plan, symbols, entry_hits, live_pcs=()):
    """Keep whole symbol extents, without guessing branch or return boundaries."""
    starts = sorted(symbols)
    active = set(entry_hits)
    for pc in live_pcs:
        index = bisect_right(starts, pc)-1
        if index >= 0:
            active.add(starts[index])
    selected = []
    for point in plan:
        index = bisect_right(starts, point['pc'])-1
        if (not point['phase'].startswith('instructions/') or index < 0
                or starts[index] in active):
            selected.append(point)
    return selected, sorted(active)


def breakpoint(address):
    # FPB on these M3/M4 boards cannot address SRAM. Patch RAM only after startup.
    return 'break' if 0x20000000 <= address < 0x40000000 else 'hbreak'


def make_batches(plan, size=5, symbols=None, addresses=None):
    """Spread whole interval pairs across ranges, never their separate endpoints."""
    starts = sorted(symbols or {})
    batches = []
    for phase, points in groupby(plan, key=lambda point: point['phase']):
        if phase == 'control':
            batches.append(dict(phase=phase, points=[]))
            continue
        paired = addresses is not None and phase.startswith('instructions/')
        ranges = {}
        for point in points:
            index = bisect_right(starts, point['pc'])-1
            owner = starts[index] if index >= 0 else point['pc']
            unit = dict(points=[point])
            if paired:
                # Pair each new grid point with its preceding grid point,
                # clipped at the current symbol entry. Earlier-pass anchors
                # are deliberately measured again in this same reset/run.
                position = bisect_left(addresses, point['pc'])
                anchor = addresses[max(0, position-point['stride'])]
                if index >= 0:
                    anchor = max(anchor, owner)
                unit = dict(points=[dict(phase=phase, pc=anchor,
                                         names=(symbols or {}).get(anchor, [])), point],
                            pair=dict(start=anchor, end=point['pc']))
            ranges.setdefault(owner, deque()).append(unit)
        pending = deque(ranges.values())
        while pending:
            batch, pairs = [], []
            # One pair per reset avoids interference from unrelated probes.
            # The entry pass still uses up to five individual entries.
            for _ in range(min(1 if paired else size, len(pending))):
                region = pending.popleft()
                unit = region.popleft()
                batch.extend(unit['points'])
                if paired:
                    pairs.append(unit['pair'])
                if region:
                    pending.append(region)
            unique = {point['pc']: point for point in batch}
            result = dict(phase=phase, points=list(unique.values()))
            if paired:
                result['pairs'] = pairs
            batches.append(result)
    return batches


def repeat_schedule(batches, repeats=3, control_every=32):
    """Repeat each pair on a fixed schedule and bracket groups with controls."""
    schedule = []
    measurements = 0
    for pair_index, batch in enumerate(batches):
        for repeat in range(repeats):
            schedule.append(dict(batch, pair_index=pair_index, repeat=repeat))
            measurements += 1
            if measurements % control_every == 0:
                schedule.append(dict(phase='control', points=[]))
    if schedule and schedule[-1]['phase'] != 'control':
        schedule.append(dict(phase='control', points=[]))
    return schedule


def atomic_json(path, value):
    temporary = path.with_suffix(path.suffix+'.tmp')
    with temporary.open('w') as stream:
        stream.write(json.dumps(value, indent=2)+'\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def resume_log(path, completed):
    """Discard an uncommitted tail; a checkpoint commits only whole reset/runs."""
    lines = path.read_text().splitlines() if path.exists() else []
    records = []
    for index, line in enumerate(lines):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            if index != len(lines)-1:
                raise ValueError(f'{path}: malformed record before final line')
            break
        if record['batch'] < completed:
            records.append(record)
    temporary = path.with_suffix(path.suffix+'.tmp')
    with temporary.open('w') as stream:
        for record in records:
            stream.write(json.dumps(record)+'\n')
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)
    return records


def gdb_script(begin, end, done, points, sample, device_id, verify=None,
               id_address=0xe0042000):
    lines = ['set pagination off', 'set confirm off', 'set remotetimeout 10',
             'target extended-remote :3333', 'monitor reset halt',
             f'if (*(unsigned int *){id_address:#x} & 0xfff) != {device_id}',
             'echo Wrong device for selected board\\n', 'quit 1', 'end']
    if verify:
        lines.append(f'monitor verify_image {{{verify}}}')
    lines += [f'{breakpoint(begin)} *{begin:#x}', f'ignore 1 {sample}',
              f'{breakpoint(done)} *{done:#x}', 'continue',
              f'if $pc != {begin:#x}', 'echo Fixture ended before selected sample\\n',
              'quit 1', 'end',
              'set $origin = *(unsigned int *)0xe0001004', 'delete breakpoints']
    lines += ['printf "SWEEP begin %u\\n", $origin',
              'printf "SWEEP caller 0x%x\\n", ((unsigned int)$lr & ~1u)']
    # Only the end marker and up to five points remain: six FPB slots total.
    lines += [f'{breakpoint(end)} *{end:#x}', 'commands', 'silent',
              f'printf "SWEEP end {end:#x} %u\\n", *(unsigned int *)0xe0001004',
              'detach', 'quit', 'end']
    if len(points) < 5 and done not in points:
        lines += [f'{breakpoint(done)} *{done:#x}', 'commands', 'silent',
                  'echo Fixture ended before end marker\\n', 'quit 1', 'end']
    for point in points:
        if point == begin:
            # We are already halted here for the first selected entry.
            lines += [f'printf "SWEEP hit {point:#x} %u\\n", $origin']
        lines += [f'{breakpoint(point)} *{point:#x}', 'commands', 'silent',
                  f'printf "SWEEP hit {point:#x} %u\\n", *(unsigned int *)0xe0001004',
                  'continue', 'end']
    lines += ['continue']
    return '\n'.join(lines) + '\n'


def parse_measurement(output):
    start = re.search(r'^SWEEP begin (\d+)$', output, re.M)
    hits = re.findall(r'^SWEEP (hit|end) (0x[0-9a-f]+) (\d+)$', output, re.M)
    if not start or not hits or hits[-1][0] != 'end':
        raise RuntimeError(f'GDB did not finish the selected input:\n{output}')
    origin = int(start[1])
    return [dict(kind=kind, pc=int(pc, 16), origin=origin, cyccnt=int(counter),
                 cycles=(int(counter)-origin) & 0xffffffff)
            for kind, pc, counter in hits]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf', type=Path, help='already uploaded device ELF')
    parser.add_argument('--board', choices=BOARDS, default='l152')
    parser.add_argument('--sample', type=int, default=0, help='zero-based marked input')
    parser.add_argument('--begin', default='mark_begin')
    parser.add_argument('--end', default='mark_end')
    parser.add_argument('--done', default='device_done')
    parser.add_argument('--output', type=Path, required=True, help='new output directory')
    parser.add_argument('--plan-only', action='store_true', help='do not connect to hardware')
    parser.add_argument('--resume', action='store_true', help='resume an existing output directory')
    parser.add_argument('--repeats', type=int, default=3, help='independent runs per pair (default: 3)')
    parser.add_argument('--control-every', type=int, default=32,
                        help='marker-only control every N pair runs (default: 32)')
    parser.add_argument('--coarse-points', type=int, default=4,
                        help='initial density relative to longest function (default: 4)')
    parser.add_argument('--dap-id', type=dap_id, help='explicit OpenOCD CPUTAPID override')
    parser.add_argument('--timeout', type=float, default=120, help='seconds per reset/run')
    args = parser.parse_args()
    if (args.sample < 0 or args.timeout <= 0 or args.coarse_points < 1
            or args.repeats < 1 or args.control_every < 1):
        parser.error('sample must be nonnegative; timeout and counts must be positive')
    args.output = args.output.resolve()
    settings = dict(board=args.board, sample=args.sample, coarse_points=args.coarse_points,
                    repeats=args.repeats, control_every=args.control_every,
                    begin_name=args.begin, end_name=args.end, done_name=args.done)
    if args.dap_id is not None:
        settings['dap_id'] = args.dap_id
    saved = None
    if args.resume:
        saved = json.loads((args.output/'plan.json').read_text())
        if saved.get('format_version') != 2 or saved.get('settings') != settings:
            parser.error('resume requires an overnight-format plan and the original sweep options')
    elf = args.output/'firmware.elf' if args.resume else args.elf.resolve()
    elf_bytes = elf.read_bytes()
    elf_hash = hashlib.sha256(elf_bytes).hexdigest()
    if saved and elf_hash != saved['elf_sha256']:
        parser.error('saved firmware ELF hash does not match the plan')
    addresses = instructions(subprocess.check_output(
        ['arm-none-eabi-objdump', '-d', str(elf)], text=True))
    symbols = code_symbols(subprocess.check_output(
        ['arm-none-eabi-nm', '-n', '--defined-only', str(elf)], text=True), addresses)
    by_name = {name: pc for pc, names in symbols.items() for name in names}
    for name in (args.begin, args.end, args.done):
        if name not in by_name:
            parser.error(f'missing code symbol: {name}')
    begin, end, done = (by_name[name] for name in (args.begin, args.end, args.done))
    if len({begin, end, done}) != 3:
        parser.error('begin, end and done must have distinct addresses')
    plan = make_plan(addresses, symbols, end, args.coarse_points)
    pairs = make_batches([p for p in plan if p['phase'].startswith('instructions/')],
                         symbols=symbols, addresses=addresses)
    entry_plan = [p for p in plan if not p['phase'].startswith('instructions/')]
    entry_batches = make_batches(entry_plan, symbols=symbols)
    maximum_runs = len(entry_batches)+len(repeat_schedule(pairs, args.repeats, args.control_every))
    if not args.resume:
        args.output.mkdir(parents=True, exist_ok=False)
        elf = args.output/'firmware.elf'
        elf.write_bytes(elf_bytes)
    metadata = saved or dict(format_version=2, settings=settings,
                    elf=str(args.elf.resolve()), elf_sha256=elf_hash,
                    board=args.board, sample=args.sample, coarse_points=args.coarse_points,
                    begin=begin, end=end, done=done,
                    semantics='every hit within selected marked input; reset per batch',
                    selection='pending entry pass', candidate_points=plan,
                    batching='one interval pair per reset; fixed repeats and controls',
                    entry_batch_count=len(entry_batches), points=entry_plan, batches=entry_batches)
    if not args.resume:
        atomic_json(args.output/'plan.json', metadata)
    print(f'{len(symbols)} code-symbol addresses; {len(addresses)} instructions; '
          f'at most {maximum_runs} reset/runs before entry filtering', flush=True)
    if args.plan_only:
        return
    # Run all entries first. Extend this list once, from their observed PCs;
    # CYCCNT values never affect selection or order.
    batches = metadata['batches']
    entry_batch_count = metadata['entry_batch_count']
    entry_hits = {begin, end}
    live_pcs = set()
    completed = 0
    if args.resume:
        checkpoint = args.output/'checkpoint.json'
        completed = json.loads(checkpoint.read_text())['completed_batches'] if checkpoint.exists() else 0
        if not 0 <= completed <= len(batches):
            parser.error('checkpoint is outside the saved schedule')
        records = resume_log(args.output/'results.jsonl', completed)
        resume_log(args.output/'breakpoints.jsonl', completed)
        ended = {r['batch'] for r in records if r['kind'] == 'end'}
        if ended != set(range(completed)):
            parser.error('checkpoint has missing completed-batch results')
        for record in records:
            if record['batch'] < entry_batch_count:
                if record['kind'] in ('hit', 'end') and record['pc'] in symbols:
                    entry_hits.add(record['pc'])
                if record['kind'] == 'begin':
                    live_pcs.add(record['caller_pc'])
        if metadata['selection'] == 'complete' and completed == len(batches):
            print('Sweep already complete.', flush=True)
            return
        print(f'Resuming at batch {completed+1}', flush=True)
    (args.output/'gdb').mkdir(exist_ok=True)
    target, device_id, id_address = BOARDS[args.board]
    with tempfile.TemporaryDirectory() as tmp, (args.output/'openocd.log').open('a') as log:
        server = subprocess.Popen(openocd_command(args.board, args.dap_id),
                                  stdout=log, stderr=subprocess.STDOUT)
        try:
            time.sleep(1)
            if server.poll() is not None:
                raise RuntimeError((args.output/'openocd.log').read_text())
            with ((args.output/'results.jsonl').open('a' if args.resume else 'x') as results,
                  (args.output/'breakpoints.jsonl').open('a' if args.resume else 'x') as placements):
                for index, batch in enumerate(batches):
                    if index < completed:
                        continue
                    script = gdb_script(begin, end, done, [p['pc'] for p in batch['points']], args.sample,
                                        device_id, elf if index == completed else None,
                                        id_address=id_address)
                    locations = [(end, 'end'), *[(p['pc'], 'probe') for p in batch['points']]]
                    if len(batch['points']) < 5 and done not in {p['pc'] for p in batch['points']}:
                        locations.append((done, 'guard'))
                    for pc, role in locations:
                        placements.write(json.dumps(dict(batch=index, phase=batch['phase'],
                                                         event='breakpoint', pc=pc, role=role))+'\n')
                    placements.flush()
                    script_path = Path(tmp)/'point.gdb'
                    script_path.write_text(script)
                    # Keep the exact commands and debugger output, including failed runs.
                    (args.output/'last.gdb').write_text(script)
                    (args.output/'gdb'/f'{index:06d}.gdb').write_text(script)
                    raw_log = args.output/'gdb'/f'{index:06d}.log'
                    try:
                        run = subprocess.run(['arm-none-eabi-gdb', '-q', '-batch',
                                              '-x', str(script_path), str(elf)],
                                             text=True, stdout=subprocess.PIPE,
                                             stderr=subprocess.STDOUT, timeout=args.timeout)
                    except subprocess.TimeoutExpired as error:
                        output = error.stdout or b''
                        if isinstance(output, bytes):
                            output = output.decode(errors='replace')
                        (args.output/'last-gdb.log').write_text(output)
                        raw_log.write_text(output)
                        raise RuntimeError(f'Batch {index} timed out; see last-gdb.log') from error
                    (args.output/'last-gdb.log').write_text(run.stdout)
                    raw_log.write_text(run.stdout)
                    if run.returncode:
                        raise RuntimeError(f'GDB failed at batch {index}; see last-gdb.log')
                    events = parse_measurement(run.stdout)
                    caller = re.search(r'^SWEEP caller (0x[0-9a-f]+)$', run.stdout, re.M)
                    if not caller:
                        raise RuntimeError('GDB did not report the begin-marker caller')
                    caller_pc = int(caller[1], 16)
                    origin = events[0]['origin']
                    results.write(json.dumps(dict(batch=index, phase=batch['phase'], kind='begin',
                                                  pc=begin, origin=origin, cyccnt=origin, cycles=0,
                                                  caller_pc=caller_pc, names=symbols[begin]))+'\n')
                    if index < entry_batch_count:
                        live_pcs.add(caller_pc)
                        entry_hits.update(event['pc'] for event in events if event['pc'] in symbols)
                    reached = set()
                    for event in events:
                        reached.add(event['pc'])
                        result = dict(batch=index, phase=batch['phase'],
                                      names=symbols.get(event['pc'], []), **event)
                        results.write(json.dumps(result)+'\n')
                    for point in batch['points']:
                        if point['pc'] not in reached:
                            results.write(json.dumps(dict(batch=index, **point,
                                                          kind='missed', cycles=None))+'\n')
                    results.flush()
                    if index+1 == entry_batch_count and metadata['selection'] != 'complete':
                        selected, active = select_interiors(plan, symbols, entry_hits, live_pcs)
                        interiors = [p for p in selected if p['phase'].startswith('instructions/')]
                        pair_batches = make_batches(interiors, symbols=symbols, addresses=addresses)
                        batches.extend(repeat_schedule(pair_batches, args.repeats, args.control_every))
                        metadata.update(selection='complete', points=selected, batches=batches,
                                        entry_hits=sorted(entry_hits), live_pcs=sorted(live_pcs),
                                        active_symbol_starts=active)
                        atomic_json(args.output/'plan.json', metadata)
                        print(f'Entry pass retained {len(active)}/{len(symbols)} symbol ranges; '
                              f'{len(plan)-len(selected)} interior PCs skipped; '
                              f'{len(batches)} total reset/runs', flush=True)
                    os.fsync(results.fileno())
                    placements.flush()
                    os.fsync(placements.fileno())
                    atomic_json(args.output/'checkpoint.json', dict(completed_batches=index+1))
                    print(f"[{index+1}/{len(batches)}] {batch['phase']}: "
                          f"{len(events)-1} hits; end {events[-1]['cycles']} cycles",
                          flush=True)
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == '__main__':
    main()
