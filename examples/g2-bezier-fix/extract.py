#!/usr/bin/env python3
"""Extract quintic initialization and the head/tail arithmetic from live g2."""
import hashlib
import json
from pathlib import Path
import re
import sys

root, out = map(Path, sys.argv[1:])
out.mkdir(parents=True, exist_ok=True)
paths = ['g2core/plan_exec.cpp', 'g2core/planner.h', 'g2core/Makefile',
         'Motate/MotateProject/motate/arch/arm.mk',
         'Motate/MotateProject/motate/platform/atmel_sam.mk']
src = (root / paths[0]).read_text()
m = re.search(r'static void _init_forward_diffs\(const (float|double) v_0, const (float|double) v_1\) \{', src)
assert m and m.group(1) == m.group(2), 'unexpected _init_forward_diffs signature'
vel_t = m.group(1)
start = m.start()
end = src.index('\n}', start) + 2
init = src[start:end]
# The complete function is retained, including double literals and narrowing.
init = init.replace('static void _init_forward_diffs(', 'extern "C" __attribute__((noinline)) void bezier_init(', 1)
velocity = re.findall(r'        mr->segment_velocity = mr->target_velocity;\n        mr->target_velocity \+= mr->forward_diff_5;', src)
diffs = re.findall(r'        mr->forward_diff_5 \+= mr->forward_diff_4;\n        mr->forward_diff_4 \+= mr->forward_diff_3;\n        mr->forward_diff_3 \+= mr->forward_diff_2;\n        mr->forward_diff_2 \+= mr->forward_diff_1;', src)
assert len(velocity) == len(diffs) == 2, 'expected identical head/tail arithmetic'
assert velocity[0] == velocity[1] and diffs[0] == diffs[1]
(out / 'kernel.cpp').write_text('#include "fixture.h"\n' + init + '\n'
    'extern "C" __attribute__((noinline)) void bezier_prime() {\n' + diffs[0] + '\n}\n'
    'extern "C" __attribute__((noinline)) void bezier_step() {\n' + velocity[0] + '\n' + diffs[0] + '\n}\n'
    'extern "C" __attribute__((noinline)) void bezier_final() {\n' + velocity[0] + '\n}\n')
planner = (root / 'g2core/planner.h').read_text()
a = planner.index('    float segments;')
b = planner.index('\n', re.search(r'    (?:float|double) forward_diff_5;', planner[a:]).end() + a)
(out / 'types.h').write_text('#pragma once\ntypedef ' + vel_t + ' vel_t;\n')
(out / 'runtime.h').write_text('#pragma once\nstruct Runtime {\n' + planner[a:b] + '\n};\n')
(out / 'source-manifest.json').write_text(json.dumps({
    'root': str(root.resolve()),
    'sha256': {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in paths},
}, indent=2) + '\n')
