#!/usr/bin/env python3
"""Reject missing kernels, constant clones, and lost runtime arithmetic."""
from pathlib import Path
import re
import sys
v, arch = Path(sys.argv[1]), sys.argv[2]
obj = (v / 'kernel-disassembly.txt').read_text()
linked = (v / 'disassembly.txt').read_text()
names = ['Planner::recalculate(', 'Planner::reverse_pass_kernel(', 'Planner::forward_pass_kernel(',
         'Planner::calculate_trapezoid_for_block(', 'Stepper::pulse_phase_isr(', 'Stepper::block_phase_isr(',
         'bench_bezier', 'bench_coeffs', 'bench_timer']
for name in names:
    assert name in obj and name in linked, name
    assert any(name in line and re.search(r'\bblx?\b', line) for line in linked.splitlines()), f'no linked call: {name}'
assert '.constprop.' not in obj and '.isra.' not in obj, 'specialized kernel clone'
for opcode in ('umull', 'smlal', 'udiv', 'ldr', 'str'):
    assert re.search(r'\b' + opcode + r'(?:eq|ne|hi|ls|gt|ge|lt|le|cs|cc)?\b', obj), opcode
if arch == 'm3':
    assert '__aeabi_fmul' in obj and '__aeabi_fsub' in obj and 'sqrtf' in obj
else:
    assert re.search(r'\bvmul\.f32\b', obj) and re.search(r'\bvsqrt\.f32\b', linked)
assert '__aeabi_dmul' not in obj and not re.search(r'\bv\w+\.f64\b', obj), 'unexpected double kernel arithmetic'
print('PASS: separate runtime kernel calls, no constant clones, live loads/stores, ARM UMULL/SMLAL and UDIV')
print('PASS: software float on M3 / hardware single precision on M7; no double kernel arithmetic')
print('NOTE: GPIO/pulse delays/endstops are stubbed; this is not a complete interrupt latency benchmark')
