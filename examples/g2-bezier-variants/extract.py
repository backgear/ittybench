#!/usr/bin/env python3
"""Extract a live kernel and apply exactly one named initialization variant."""
import hashlib
import json
from pathlib import Path
import re
import sys

root, out = map(Path, sys.argv[1:3])
variant = sys.argv[3]
assert variant in ('original', 'shared-double', 'shared-float')
out.mkdir(parents=True, exist_ok=True)
paths = ['g2core/plan_exec.cpp', 'g2core/planner.h', 'g2core/Makefile',
         'Motate/MotateProject/motate/arch/arm.mk',
         'Motate/MotateProject/motate/platform/atmel_sam.mk']
src = (root / paths[0]).read_text()
start = src.index('static void _init_forward_diffs(const float v_0, const float v_1) {')
end = src.index('\n}', start) + 2
init = src[start:end]
# The complete function is retained, including double literals and narrowing.
init = init.replace('static void _init_forward_diffs(', 'extern "C" __attribute__((noinline)) void bezier_init(', 1)
original_init = init
coefficients = '''    float A = -6.0 * v_0 + 6.0 * v_1;
    float B = 15.0 * v_0 - 15.0 * v_1;
    float C = -10.0 * v_0 + 10.0 * v_1;'''
assert init.count(coefficients) == 1
if variant == 'shared-double':
    init = init.replace(coefficients, '''    const double dv = double(v_1) - double(v_0);
    const float A = 6.0 * dv;
    const float B = -15.0 * dv;
    const float C = 10.0 * dv;''')
elif variant == 'shared-float':
    init = init.replace(coefficients, '''    const float dv = v_1 - v_0;
    const float A = 6.0f * dv;
    const float B = -15.0f * dv;
    const float C = 10.0f * dv;''')
    # Change active initialization literals, not global compiler FP semantics.
    a = init.index('    const float dv =')
    init = init[:a] + re.sub(r'\b(\d+\.\d+)\b(?![\w.])', r'\1f', init[a:])
import difflib
(out / 'variant.patch').write_text(''.join(difflib.unified_diff(
    original_init.splitlines(True), init.splitlines(True),
    fromfile='original-init', tofile=variant + '-init')))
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
b = planner.index('\n', planner.index('    float forward_diff_5;', a))
(out / 'runtime.h').write_text('#pragma once\nstruct Runtime {\n' + planner[a:b] + '\n};\n')
(out / 'source-manifest.json').write_text(json.dumps({
    'root': str(root.resolve()),
    'variant': variant,
    'sha256': {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in paths},
}, indent=2) + '\n')
