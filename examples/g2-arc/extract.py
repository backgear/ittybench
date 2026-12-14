#!/usr/bin/env python3
"""Extract g2's per-segment arc arithmetic (the body of cm_arc_callback, minus the planner calls)
and the cmArc_t fields it touches, from a live checkout."""
import hashlib, json, re, sys
from pathlib import Path

root, out = map(Path, sys.argv[1:])
out.mkdir(parents=True, exist_ok=True)
paths = ['g2core/plan_arc.cpp', 'g2core/canonical_machine.h']
src = (root / paths[0]).read_text()
a = src.index('stat_t cm_arc_callback(cmMachine_t *_cm)')
b = src.index('    if (mp_planner_is_full(mp)) {', a)
b = src.index('    }\n', b) + len('    }\n')        # first statement after the planner-full guard
c = src.index('    mp_aline(&(_cm->arc.gm));', b)       # stop before the planner call
body = src[b:c].rstrip() + '\n'
assert 'sin(' in body and 'cos(' in body and 'theta' in body, 'unexpected arc callback body'
(out / 'kernel.cpp').write_text('#include "fixture.h"\n#include <math.h>\n'
    'extern "C" __attribute__((noinline)) void arc_segment(cmMachine_t *_cm) {\n' + body + '}\n')

# cmArc_t members the callback and the setup code use, with their declared types and order.
hdr = (root / paths[1]).read_text()
s = hdr.index('typedef struct cmArc {') if 'typedef struct cmArc {' in hdr else hdr.index('typedef struct cmArc')
e = hdr.index('} cmArc_t;', s)
block = hdr[s:e]
wanted = ['radius', 'theta', 'theta_start', 'linear_start', 'linear_pos', 'angular_travel', 'linear_travel',
          'rotations', 'plane_axis_0', 'plane_axis_1', 'linear_axis', 'segments', 'segment_count',
          'segment_theta', 'segment_linear_travel', 'center_0', 'center_1']
fields, has = [], []
for m in re.finditer(r'^\s+(float|double|int32_t|cmAxes)\s+(\w+);', block, re.M):
    if m.group(2) in wanted:
        fields.append(f'    {m.group(1)} {m.group(2)};')
        has.append(m.group(2))
(out / 'arcstate.h').write_text('#pragma once\n#include <stdint.h>\n#define AXES 9\n'
    'typedef enum { AXIS_X = 0, AXIS_Y, AXIS_Z, AXIS_A, AXIS_B, AXIS_C, AXIS_U, AXIS_V, AXIS_W } cmAxes;\n'
    'struct ArcState {\n' + '\n'.join(fields) + '\n    struct { float target[AXES]; } gm;\n};\n'
    'struct cmMachine_t { ArcState arc; };\n' + ''.join(f'#define HAS_{n} 1\n' for n in has))
(out / 'source-manifest.json').write_text(json.dumps({
    'root': str(root.resolve()),
    'sha256': {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in paths},
    'extracted_body': body,
}, indent=2) + '\n')
