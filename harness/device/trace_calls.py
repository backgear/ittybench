#!/usr/bin/env python3
"""Record selected function entries for one input; firmware must already be uploaded."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

from compare import PROFILES


def group_sample(log, group, sample):
    offset = 0
    for line in log.splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        name, count = line.split()
        count = int(count)
        if name == group:
            if not 0 <= sample < count:
                raise ValueError(f'{group}: sample {sample} outside 0..{count-1}')
            return offset + sample
        offset += count
    raise ValueError(f'unknown group {group}')


def breakpoint_kind(address, mode='auto', board=None):
    # H750's FPB supports SRAM PCs; avoid patching cached executable memory.
    # The older M3/M4 probes need software breakpoints for SRAM.
    software = mode == 'software' or (mode == 'auto' and board != 'h750'
                                     and 0x20000000 <= address < 0x40000000)
    return 'break' if software else 'hbreak'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('elf', type=Path)
    p.add_argument('--functions', nargs='*', help='symbols, symbol+offset expressions, or absolute hex PCs')
    p.add_argument('--sample', type=int, default=0)
    p.add_argument('--board', choices=[*PROFILES, 'h750'], default='l152')
    p.add_argument('--group', help='named scenario; --sample is then relative to this group')
    p.add_argument('--groups', type=Path, help='benchmark.out describing scenario order/counts')
    p.add_argument('--breakpoints', choices=['auto', 'hardware', 'software'], default='auto')
    p.add_argument('--values', nargs='*', default=[], help='NAME=GDB_EXPRESSION scalar values to record at each stop')
    p.add_argument('--verify-image', action='store_true', help='check the uploaded ELF before tracing')
    p.add_argument('--first-hit', action='store_true', help='disable each internal point after its first selected hit')
    p.add_argument('--disable-folding', action='store_true', help='set Cortex-M3 ACTLR.DISFOLD for diagnosis')
    p.add_argument('--scope', help='count invocations of this function within the selected input')
    p.add_argument('--scope-end', help='return-instruction address, e.g. Append+0x24c')
    p.add_argument('--calls', nargs='+', type=int, default=[1, 7], help='zero-based scoped invocations')
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    if a.functions is None:
        a.functions = [] if a.scope else ['Plan', 'CopyPlan', 'MotionSqrt', 'IntSqrtNorm']
    relative_sample = a.sample
    if a.group:
        if not a.groups:
            p.error('--group requires --groups benchmark.out')
        a.sample = group_sample(a.groups.read_text(), a.group, a.sample)
    limit = 2 if a.scope else 4
    if len(a.functions) > limit or a.sample < 0 or min(a.calls) < 0:
        p.error(f'use at most {limit} points and nonnegative sample/call indices')
    if bool(a.scope) != bool(a.scope_end):
        p.error('--scope and --scope-end must be used together')
    symbols = {}
    for line in subprocess.check_output(['arm-none-eabi-nm', '-n', str(a.elf)], text=True).splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[1] in 'tTW':
            symbols[fields[2]] = int(fields[0], 16) & ~1
    expected_id = {'l152': 0x437, 'f446': 0x421, 'h750': 0x450}[a.board]
    id_addr = 0x5c001000 if a.board == 'h750' else 0xe0042000
    commands = ['set pagination off', 'set confirm off', 'target extended-remote :3333',
                'monitor reset halt',
                f'if (*(unsigned int *){id_addr:#x} & 0xfff) != {expected_id}',
                'echo Connected device does not match selected board\\n', 'quit 1', 'end',
                f'set $sample = {a.sample-1}', 'set $active = 0', 'set $call = -1', 'set $inside = 0']
    if a.verify_image:
        commands.append(f'monitor verify_image {{{a.elf.resolve()}}}')
    scoped = [a.scope, a.scope_end] if a.scope else []
    scope_name = a.scope.partition('=')[0] if a.scope else None
    scope_end_name = a.scope_end.partition('=')[0] if a.scope else None
    expressions = ['mark_begin', 'mark_end', *scoped, *a.functions]
    enabled = ' '.join(str(n) for n in range(2, len(expressions)+1))
    placements = []
    value_specs = [value.split('=', 1) for value in a.values]
    if any(len(value) != 2 for value in value_specs):
        p.error('--values requires NAME=GDB_EXPRESSION')
    value_format = ''.join(f' {name}=%.17g' for name, _ in value_specs)
    value_arguments = ''.join(f', (double)({expr})' for _, expr in value_specs)
    for expression in expressions:
        # Labels let hardware and QEMU use different absolute PCs for the same event.
        name, labeled, location = expression.partition('=')
        if not labeled:
            location = name
        # An address breakpoint stops before the prologue, unlike a source breakpoint.
        base, separator, offset = location.partition('+')
        address = (int(base, 0) if base.startswith('0x') else symbols[base]) + (int(offset, 0) if separator else 0)
        kind = breakpoint_kind(address, a.breakpoints, a.board)
        placements.append(dict(name=name, pc=address, kind=kind))
        commands += [f'{kind} *0x{address:x}', 'commands', 'silent']
        if name == 'mark_begin':
            commands += ['set $sample = $sample + 1', f'set $active = ($sample == {a.sample})',
                         f'enable {enabled}']
            if a.disable_folding:
                commands += ['if $active', 'set *(unsigned int *)0xe000e008 = *(unsigned int *)0xe000e008 | 4', 'end']
        if name == scope_name:
            commands += ['if $active', 'set $call = $call + 1', 'set $inside = 1', 'end']
        if a.scope and name not in ('mark_begin', 'mark_end'):
            selected = ' || '.join(f'$call == {n}' for n in a.calls)
            commands += [f'if $active && $inside && ({selected})',
                         f'printf "ITTY {name}#%d %u{value_format}\\n", $call, *(unsigned int *)0xe0001004{value_arguments}']
            if name == scope_end_name:
                commands += [f'if $call == {max(a.calls)}', 'detach', 'quit', 'end']
        else:
            commands += ['if $active', f'printf "ITTY {name} %u{value_format}\\n", *(unsigned int *)0xe0001004{value_arguments}']
        if a.first_hit and name not in ('mark_begin', 'mark_end'):
            commands += ['disable $_hit_bpnum']
        if name == 'mark_end':
            commands += ['detach', 'quit']
        commands += ['end']
        if name == scope_end_name:
            commands += ['set $inside = 0']
        commands += ['continue', 'end']
    commands += [f'disable {enabled}', f'ignore 1 {a.sample}', 'continue']
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        script = tmp / 'trace.gdb'
        script.write_text('\n'.join(commands) + '\n')
        with (tmp / 'openocd.log').open('w') as log:
            server = subprocess.Popen(['openocd', '-f', 'interface/stlink.cfg', '-f',
                                       {'l152': 'target/stm32l1.cfg', 'f446': 'target/stm32f4x.cfg',
                                        'h750': 'target/stm32h7x.cfg'}[a.board],
                                       '-c', 'reset_config none'],
                                      stdout=log, stderr=subprocess.STDOUT)
            try:
                time.sleep(1)
                if server.poll() is not None:
                    raise RuntimeError((tmp / 'openocd.log').read_text())
                output = subprocess.check_output(['arm-none-eabi-gdb', '-q', '-batch',
                                                  '-x', str(script), str(a.elf.resolve())],
                                                 text=True, stderr=subprocess.STDOUT, timeout=120)
            finally:
                server.terminate()
                server.wait(timeout=10)
    raw_events = re.findall(r'^ITTY (\S+) (\d+)(.*)$', output, re.M)
    events = [(name, int(cycles)) for name, cycles, _ in raw_events]
    expected_end = f'{scope_end_name}#{max(a.calls)}' if a.scope else 'mark_end'
    if not events or events[0][0] != 'mark_begin' or events[-1][0] != expected_end:
        raise RuntimeError(output)
    origin = events[0][1]
    result = dict(sample=a.sample, board=a.board, group=a.group, group_sample=relative_sample,
                  placements=placements, functions=a.functions, scope=scope_name, scope_end=scope_end_name,
                  image_verified=a.verify_image, first_hit=a.first_hit,
                  calls=a.calls, disable_folding=a.disable_folding,
                  events=[dict(name=n, cycles=(c-origin) & 0xffffffff) for n, c in events])
    if value_specs:
        for event, (_, _, values) in zip(result['events'], raw_events):
            event['values'] = {name: float(value) for name, value in re.findall(r'(\S+)=([^ ]+)', values.strip())}
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2) + '\n')
    print(f'{len(events)} events; {result["events"][-1]["cycles"]} cycles with breakpoints')


if __name__ == '__main__':
    main()
