#!/usr/bin/env python3
"""Expand compressed commands independently for the MCU timestamp oracle."""
import json
from pathlib import Path
import sys


def generate(build):
    scenarios = json.loads((build/'planner.json').read_text())
    commands = [[[] for _ in range(3)] for _ in scenarios]
    for line in (build/'host/benchmark.out').read_text().splitlines():
        if line.startswith('# CMD '):
            n, a, tag, interval, count, add = map(int, line.split()[2:])
            assert tag in (1, 2)
            commands[n][a].append((tag, interval, count, add))
    lines = ['struct command { unsigned tag, interval, count; int add; };',
             'struct stream { const struct command *cmd; unsigned count; '
             'const unsigned *ticks; const int *positions; unsigned steps; int final; };']
    for n, s in enumerate(scenarios):
        for a, cmds in enumerate(commands[n]):
            ticks, positions = [], []
            clock, pos = 72000000, 0
            direction = -1
            for tag, interval, count, add in cmds:
                if tag == 2:
                    direction = 1 if interval else -1
                    continue
                assert 0 < count <= 65535 and -32768 <= add <= 32767
                for i in range(count):
                    clock += interval + i*add
                    assert not ticks or clock > ticks[-1]
                    ticks.append(clock)
                    pos += direction
                    positions.append(pos)
            assert len(ticks) == s['steps'][a] and pos == s['final'][a]
            name = f's{n}_{a}'
            lines += [f'static const struct command {name}_cmd[] = {{',
                      *['{%d,%d,%d,%d},' % c for c in cmds], '};',
                      f'static const unsigned {name}_ticks[] = {{'+','.join(map(str, ticks or [0]))+'};',
                      f'static const int {name}_pos[] = {{'+','.join(map(str, positions or [0]))+'};']
    lines.append('static const struct stream streams[][3] = {')
    for n, s in enumerate(scenarios):
        lines.append('{')
        for a, cmds in enumerate(commands[n]):
            name = f's{n}_{a}'
            lines.append('{%s_cmd,%d,%s_ticks,%s_pos,%d,%d},' %
                         (name, len(cmds), name, name, s['steps'][a], s['final'][a]))
        lines.append('},')
    lines.append('};')
    lines.append('static const char *scenario_names[] = {'+
                 ','.join(json.dumps(s['name']) for s in scenarios)+'};')
    (build/'streams.h').write_text('\n'.join(lines)+'\n')


if __name__ == '__main__':
    generate(Path(sys.argv[1]))
