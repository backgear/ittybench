#!/usr/bin/env python3
"""Copy g2core's planner sources from a live checkout and write profile.h from a settings file.

    extract.py G2_ROOT OUT [settings_othermill.h] [FEED]

The planner is compiled from OUT/g2core (five .cpp files plus every header, since they include each
other freely). Settings are resolved as the firmware's preprocessor would: #include "settings_*.h" is
expanded, a later #define replaces an earlier one only after #undef, and names the file leaves
undefined fall back to settings_default.h. X uses the motor mapped to AXIS_X.
"""
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

PLANNER = ['planner.cpp', 'plan_line.cpp', 'plan_zoid.cpp', 'plan_exec.cpp', 'util.cpp']


def settings_source(sdir, name, depth=0):
    src = (sdir / name).read_text()
    if depth > 3:
        return src
    return re.sub(r'^\s*#\s*include\s+"(settings_[^"]+\.h)".*$',
                  lambda m: settings_source(sdir, m.group(1), depth + 1), src, flags=re.M)


def resolve(src, name, depth=0):
    ms = list(re.finditer(rf'^\s*#\s*define\s+{name}\s+([^/\n]+?)\s*(//.*)?$', src, re.M))
    if not ms:
        return None
    pick = ms[0]
    for m in ms[1:]:
        if re.search(rf'^\s*#\s*undef\s+{name}\b', src[pick.end():m.start()], re.M):
            pick = m
    expr = pick.group(1).strip()
    if depth < 4:
        expr = re.sub(r'\b([A-Z_][A-Z0-9_]*)\b',
                      lambda t: str(resolve(src, t.group(1), depth + 1) or t.group(1)), expr)
    try:
        return float(eval(expr, {'__builtins__': {}}))
    except Exception:
        return expr


def main():
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    settings = sys.argv[3] if len(sys.argv) > 3 else 'settings_othermill.h'
    feed = float(sys.argv[4]) if len(sys.argv) > 4 else 800.0
    src = root / 'g2core'
    for p in PLANNER:
        if not (src / p).is_file():
            sys.exit(f'{src / p}: missing; set G2_ROOT to a g2 checkout')
    dst = out / 'g2core'
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=lambda d, names: [n for n in names if n.endswith('.cpp') and n not in PLANNER
                                                       and Path(d) == src])
    sdir = src / 'settings'
    full = settings_source(sdir, settings) + '\n' + (sdir / 'settings_default.h').read_text()
    axis = lambda n: re.sub(r'_(EXTERNAL|INTERNAL)$', '', str(resolve(full, f'M{n}_MOTOR_MAP')).replace('AXIS_', ''))
    mx = next((n for n in range(1, 7) if axis(n) == 'X'), 1)
    vals = {'XJM': resolve(full, 'X_JERK_MAX'), 'JT': resolve(full, 'JUNCTION_INTEGRATION_TIME'),
            'TRAVEL': resolve(full, f'M{mx}_TRAVEL_PER_REV'), 'MICROSTEPS': resolve(full, f'M{mx}_MICROSTEPS'),
            'VMAX': resolve(full, 'X_FEEDRATE_MAX'), 'FEED': feed}
    bad = {k: v for k, v in vals.items() if not isinstance(v, float)}
    if bad:
        sys.exit(f'{settings}: could not resolve {bad}')
    (out / 'profile.h').write_text(f'// {settings} from {root}, job feed F{feed:g}\n#pragma once\n'
                                   + ''.join(f'#define PROFILE_{k} {v!r}f\n' for k, v in vals.items()))
    hashed = [f'g2core/{p}' for p in PLANNER] + [f'g2core/settings/{settings}', 'g2core/settings/settings_default.h']
    (out / 'source-manifest.json').write_text(json.dumps({
        'root': str(root.resolve()), 'settings': settings, 'profile': vals,
        'motion_paths_sha256': hashlib.sha256((Path(__file__).resolve().parents[2] / 'workloads/motion_paths.h').read_bytes()).hexdigest(),
        'sha256': {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in hashed},
    }, indent=2) + '\n')


if __name__ == '__main__':
    main()
