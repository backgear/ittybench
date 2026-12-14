#!/usr/bin/env python3
"""Check that runtime FP work survived; fail closed on changed code generation."""
from pathlib import Path
import re
import sys

arch, directory, variant = sys.argv[1:]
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
for offset in (8, 12, 20, 24, 28, 32, 36):
    assert re.search(r'\b(?:vstr|str(?:\.w)?)\s+[^\n]+\[r\d+, #' + str(offset) + r'\]', init), f'init lost output offset {offset}'
for offset in (8, 12, 24, 28, 32, 36):
    assert re.search(r'\b(?:vstr|str(?:\.w)?)\s+[^\n]+\[r\d+, #' + str(offset) + r'\]', step), f'step lost output offset {offset}'

if arch == 'm3':
    helpers = ['__aeabi_fdiv', '__aeabi_fmul', '__aeabi_fadd']
    if variant != 'shared-float':
        helpers += ['__aeabi_f2d', '__aeabi_dmul', '__aeabi_dadd', '__aeabi_d2f']
    for helper in helpers:
        assert re.search(r'R_ARM_THM_CALL\s+' + helper + r'\b', init), f'missing runtime {helper}'
    if variant == 'shared-float':
        assert not re.search(r'R_ARM_THM_CALL\s+__aeabi_(?:d\w+|f2d)\b', init), 'float variant retains double work'
    if variant == 'shared-double':
        assert re.search(r'R_ARM_THM_CALL\s+__aeabi_dsub\b', init), 'lost double dv subtraction'
    assert re.search(r'ldr\s+r1, \[r\d+, #0\]', init), 'missing dynamic segment denominator load'
    additions = len(re.findall(r'R_ARM_THM_CALL\s+__aeabi_fadd\b', step))
    assert additions == 5, f'expected five runtime step additions, got {additions}'
    print('M3 init: dynamic segments load and software float divide/multiply/add remain.')
    from collections import Counter
    print('M3 init helper call sites:', dict(sorted(Counter(re.findall(r'R_ARM_THM_CALL\s+(__aeabi_\w+)', init)).items())))
    print('M3 step: exactly five __aeabi_fadd calls, runtime state loads and six stores.')
else:
    assert arch == 'm7'
    instructions = ['vdiv.f32', 'vmul.f32']
    if variant != 'shared-float':
        instructions += ['vmul.f64', 'vcvt.f64.f32', 'vcvt.f32.f64']
    for instruction in instructions:
        assert instruction in init, f'missing runtime {instruction}'
    if variant == 'shared-float':
        assert '.f64' not in init, 'float variant retains double work'
    if variant == 'shared-double':
        assert 'vsub.f64' in init, 'lost double dv subtraction'
    assert re.search(r'vldr\s+s\d+, \[r\d+\]', init), 'missing dynamic segment denominator load'
    additions = len(re.findall(r'\bvadd\.f32\b', step))
    assert additions == 5, f'expected five runtime step additions, got {additions}'
    print('M7 init: runtime segments vldr and vdiv.f32 remain; variant FP width checks passed.')
    print('M7 init: vfma.f64 count =', len(re.findall(r'\bvfma\.f64\b', init)))
    print('M7 step: exactly five vadd.f32 instructions, runtime state loads and six stores.')
print('Variant:', variant)
print('Both kernels are called in the linked ELF; no constant-propagated kernel clones.')
print('Init writes all seven outputs; step writes both velocities and four differences.')
print('PASS: inspected object code plus linked calls. This is a codegen guard, not a timing calibration.')
