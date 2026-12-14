#!/usr/bin/env python3
"""Extract the live DDA ISR and its commented alternative; fail on source drift."""
import hashlib
import json
import pathlib
import re
import sys

root, out = map(pathlib.Path, sys.argv[1:])
out.mkdir(parents=True, exist_ok=True)
paths = ['g2core/stepper.cpp', 'g2core/stepper.h', 'g2core/encoder.h',
         'g2core/Makefile', 'Motate/MotateProject/motate/arch/arm.mk',
         'Motate/MotateProject/motate/MotateUtilities.h']
sources = {p: (root / p).read_text() for p in paths}
stepper = sources[paths[0]]
start = stepper.index('template<>\nvoid dda_timer_type::interrupt()\n{')
end = stepper.index('} // MOTATE_TIMER_INTERRUPT', start)
body = stepper[start:end].split('{', 1)[1]
a = body.index('//  The following code would work,')
b = body.index('    // process DDAs for each motor', a)
c = body.index('    // Process end of segment.', b)
comment = body[a:b]
loop = '\n'.join(line[2:] for line in comment.splitlines()[1:] if line.startswith('//'))
assert 'for (uint8_t motor=0; motor<MOTORS; motor++)' in loop
assert 'INCREMENT_ENCODER(motor)' in loop
unrolled = body[:a] + body[b:]
looped = body[:a] + loop + '\n' + body[c:]
for name, code in [('unrolled', unrolled), ('loop', looped)]:
    (out / (name + '.cpp')).write_text(
        '#include "fixture.h"\n'
        '__attribute__((noinline, section(".hot_func")))\n'
        'void dda_' + name + '() {\n' + code + '}\n')
structs = []
for file, names in [('g2core/stepper.h', ['stRunMotor', 'stRunSingleton']),
                    ('g2core/encoder.h', ['enEncoder', 'enEncoders'])]:
    for name in names:
        match = re.search(r'typedef struct ' + name + r' \{.*?\n\} \w+;', sources[file], re.S)
        assert match, name
        structs.append(match.group())
macro = re.search(r'^#define INCREMENT_ENCODER\(m\).*$', sources['g2core/encoder.h'], re.M).group()
substeps = re.search(r'^#define DDA_SUBSTEPS .*$', sources['g2core/stepper.h'], re.M).group()
(out / 'runtime.h').write_text('#pragma once\n' + substeps + '\n' + macro + '\n' + '\n'.join(structs) + '\n')
(out / 'source-manifest.json').write_text(json.dumps({
    'root': str(root.resolve()),
    'sha256': {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in paths},
}, indent=2) + '\n')
