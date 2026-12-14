#!/usr/bin/env python3
"""Extract complete Marlin functions, retaining their conditional branches and arithmetic."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

root, out = map(Path, sys.argv[1:])
src = root / 'Marlin/src'
out.mkdir(parents=True, exist_ok=True)
manifest = {}

def text(name):
    p = src / name
    data = p.read_bytes()
    manifest[name] = hashlib.sha256(data).hexdigest()
    return data.decode()

def function(source, name, last=False):
    # Count braces in code, not in comments or assembler strings.
    masked = re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',
                    lambda m: ' ' * len(m[0]), source, flags=re.S)
    matches = list(re.finditer(r'^[ \t]*(?:FORCE_INLINE\s+)?(?:static\s+)?[\w:*]+\s+' + re.escape(name) + r'\([^;{}]*\)\s*\{', masked, re.M))
    if not matches:
        raise RuntimeError(f'missing function {name}')
    m = matches[-1 if last else 0]
    pos, depth = m.end(), 1
    while depth:
        depth += (masked[pos] == '{') - (masked[pos] == '}')
        pos += 1
    return source[m.start():pos].strip() + '\n'

planner = text('module/planner.cpp')
stepper = text('module/stepper.cpp')
header = text('module/planner.h')
parts = ['#include "fixture.h"\n']
parts += [function(planner, 'get_period_inverse', last=True)]
for name in ('get_current_block', 'calculate_trapezoid_for_block', 'reverse_pass_kernel', 'forward_pass_kernel', 'reverse_pass', 'recalculate_trapezoids', 'recalculate'):
    parts += [function(planner, 'Planner::' + name)]
for name in ('_calc_bezier_curve_coeffs', '_eval_bezier_curve'):
    parts += [function(stepper, 'Stepper::' + name, last=True)]
for name in ('calc_timer_interval', 'calc_multistep_timer_interval', 'set_axis_moved_for_current_block', 'pulse_phase_isr', 'block_phase_isr'):
    parts += [function(stepper, 'Stepper::' + name)]
parts += ['''extern "C" __attribute__((noinline,noclone)) int32_t bench_bezier(uint32_t t) {
  return Stepper::_eval_bezier_curve(t);
}
extern "C" __attribute__((noinline,noclone)) void bench_coeffs(int32_t a, int32_t b, uint32_t inv) {
  Stepper::_calc_bezier_curve_coeffs(a, b, inv);
}
extern "C" __attribute__((noinline,noclone)) uint32_t bench_timer(uint32_t rate) {
  return Stepper::calc_timer_interval(rate);
}
''']
(out / 'kernel.cpp').write_text('\n'.join(parts))
flags_start = header.index('enum BlockFlagBit {')
flags_end = header.index('} block_flags_t;', flags_start) + len('} block_flags_t;')
block_start = header.index('typedef struct PlannerBlock {')
block_end = header.index('} block_t;', block_start) + len('} block_t;')
(out / 'block.inc').write_text(header[flags_start:flags_end] + '\n' + header[block_start:block_end] + '\n')
helpers = '#pragma once\n'
for name in ('max_allowable_speed_sqr', 'final_speed', 'release_current_block'):
    helpers += function(header, name)
helpers += function(text('module/stepper.h'), 'discard_current_block')
# Helpers live in two different classes.
(out / 'planner-helpers.inc').write_text(helpers[:helpers.index('FORCE_INLINE static void discard_current_block')])
(out / 'stepper-helpers.inc').write_text(function(text('module/stepper.h'), 'discard_current_block'))
for name in ('core/macros.h', 'HAL/shared/math_32bit.h'):
    data = text(name)
    target = out / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(data)
# Record configuration provenance even though the benchmark does not build Arduino.
for name in ('HAL/STM32/timers.h',):
    text(name)
for name in ('ini/stm32-common.ini', 'ini/stm32f1.ini', 'ini/stm32h7.ini', 'platformio.ini'):
    manifest[name] = hashlib.sha256((root / name).read_bytes()).hexdigest()
fixture = Path(__file__).resolve().parent
benchmark_files = [fixture / name for name in ('extract.py', 'fixture.h', 'main.cpp', 'inputs.cpp', 'inputs.h', 'run.sh', 'link.ld', 'check_disassembly.py')]
benchmark_files += [fixture.parent.parent / 'workloads/motion_paths.h']
(out / 'source-manifest.json').write_text(json.dumps({
    'root': str(root.resolve()),
    'revision': subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip(),
    'sha256': manifest,
    'benchmark_sha256': {str(p.relative_to(fixture.parent.parent)): hashlib.sha256(p.read_bytes()).hexdigest() for p in benchmark_files},
}, indent=2) + '\n')
