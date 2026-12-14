#!/usr/bin/env python3
"""Fail closed if the kernel stopped doing runtime trig, then describe what it actually calls."""
from pathlib import Path
import re, sys
arch, directory = sys.argv[1:]
obj = (Path(directory) / 'kernel-disassembly.txt').read_text()
linked = (Path(directory) / 'disassembly.txt').read_text()
m = re.search(r'^0+ <arc_segment>:\n(.*?)(?=\nDisassembly|\Z)', obj, re.M | re.S)
assert m, 'missing standalone kernel: arc_segment'
body = m.group(1)
assert re.search(r'R_ARM_THM_CALL\s+sinf?\b', body) and re.search(r'R_ARM_THM_CALL\s+cosf?\b', body), 'kernel lost its runtime sin/cos calls'
assert re.search(r'\bbl(?:\.w)?\s+[0-9a-f]+ <arc_segment>', linked), 'missing real call to arc_segment'
calls = sorted(set(re.findall(r'R_ARM_THM_CALL\s+(\w+)', body)))
print('arc_segment calls:', ', '.join(calls))
if arch == 'm7':
    print('f32 ops: vadd', len(re.findall(r'\bvadd\.f32\b', body)), 'vmul', len(re.findall(r'\bvmul\.f32\b|\bvfma\.f32\b|\bvmla\.f32\b', body)),
          'f64 ops:', len(re.findall(r'\.f64\b', body)))
print('PASS: runtime sinf/cosf and a real call to the extracted kernel (codegen guard, not a timing calibration).')
