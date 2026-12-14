#!/usr/bin/env python3
"""Check that runtime FP work survived; fail closed on changed code generation."""
from pathlib import Path
import re
import sys

arch, directory = sys.argv[1:]
vel = (Path(directory) / 'types.h').read_text().split()[-2]
root = Path(directory)
obj = (root / 'kernel-disassembly.txt').read_text()
linked = (root / 'disassembly.txt').read_text()
symbols = (root / 'symbols.txt').read_text()

def function(name):
    match = re.search(r'^0+ <' + name + r'>:\n(.*?)(?=\nDisassembly|\Z)', obj, re.M | re.S)
    assert match, f'missing standalone kernel: {name}'
    block = match.group(1)
    assert re.search(r'R_ARM_ABS32\s+mr\b', block), f'{name} lost runtime mr pointer'
    return block

init, step = function('bezier_init'), function('bezier_step')
assert not re.search(r'bezier_(?:init|step)[^\n]*\.(?:constprop|isra)', symbols), 'specialized kernel clone'
for name in ('bezier_init', 'bezier_step'):
    assert re.search(r'\bbl(?:\.w)?\s+[0-9a-f]+ <' + name + r'>', linked), f'missing real call to {name}'
# Every output field is written, not reduced to a single sink or return constant.
outs = set(re.findall(r'\b(?:vstr|str(?:\.w)?|strd)\s+[^\n]+\[r\d+, #(\d+)\]', init))
assert len(outs) >= 7, f'init writes only {len(outs)} offsets'
outs = set(re.findall(r'\b(?:vstr|str(?:\.w)?|strd)\s+[^\n]+\[r\d+, #(\d+)\]', step))
assert len(outs) >= 6, f'step writes only {len(outs)} offsets'

if arch == 'm3':
    if vel == 'float':
        for helper in ('__aeabi_fdiv', '__aeabi_fmul', '__aeabi_fadd', '__aeabi_f2d', '__aeabi_dmul', '__aeabi_dadd', '__aeabi_d2f'):
            assert re.search(r'R_ARM_THM_CALL\s+' + helper + r'\b', init), f'missing runtime {helper}'
        additions = len(re.findall(r'R_ARM_THM_CALL\s+__aeabi_fadd\b', step))
    else:
        for helper in ('__aeabi_ddiv', '__aeabi_dmul', '__aeabi_dadd'):
            assert re.search(r'R_ARM_THM_CALL\s+' + helper + r'\b', init), f'missing runtime {helper}'
        additions = len(re.findall(r'R_ARM_THM_CALL\s+__aeabi_dadd\b', step))
    assert additions == 5, f'expected five runtime step additions, got {additions}'
    print(f'M3 ({vel}): software float helpers present; step has exactly five additions.')
else:
    assert arch == 'm7'
    suffix = 'f32' if vel == 'float' else 'f64'
    for instruction in ('vdiv.' + suffix, 'vmul.' + suffix):
        assert instruction in init, f'missing runtime {instruction}'
    additions = len(re.findall(r'\bvadd\.' + suffix + r'\b', step))
    assert additions == 5, f'expected five runtime step additions, got {additions}'
    print(f'M7 ({vel}): runtime {suffix} divide/multiply in init; step has exactly five {suffix} additions.')
print('Both kernels are called in the linked ELF; no constant-propagated kernel clones.')
print('Init writes all seven outputs; step writes both velocities and four differences.')
print('PASS: inspected object code plus linked calls. This is a codegen guard, not a timing calibration.')
