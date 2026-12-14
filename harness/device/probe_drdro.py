#!/usr/bin/env python3
"""Probe exact PCs in a named drDRO scenario and write a matched Markdown report."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
from statistics import mean
import subprocess
import sys

from compare import PROFILES
from compare_events import render
from trace_calls import group_sample
from validate import HERE, ROOT, run, toolchain

GROUPS = ['disabled', 'fractional-sync', 'index-accelerate-cap', 'negative-jog', 'jog-stop']
ISR = 'SynchroRefreshTimerIsr'


def boundary_points(elf):
    text = subprocess.check_output(['arm-none-eabi-objdump', '-d', f'--disassemble={ISR}', str(elf)], text=True)
    returns = []
    for line in text.splitlines():
        if re.search(r'\b(?:pop|ldmia)(?:\.w)?\s+.*\bpc\b', line):
            returns.append(int(line.split(':', 1)[0].strip(), 16))
    if len(returns) != 1:
        raise ValueError(f'{elf}: expected one ISR return, found {len(returns)}; supply explicit points')
    return [f'entry={ISR}', f'return=0x{returns[0]:x}']


def saved_sram_analysis(output):
    """Change only replay memory rules; compare with the existing L152 samples."""
    directory = ROOT/'build/device-model/l152/drdro'
    if not (directory/'benchmark.pcs').exists():
        directory = ROOT/'build/drdro-isr/m3'
    records = ROOT/'docs/measurements/l152'
    hardware = json.loads((records/'drdro.json').read_text())
    saved = json.loads((records/'drdro-model.json').read_text())
    command = [sys.executable, ROOT/'harness/count.py', directory/'benchmark.elf', '-',
               directory/'benchmark.out', '--cpu', 'm3', '--ws', '1',
               '--pc-trace', directory/'benchmark.pcs']
    baseline = json.loads(run(*command, capture_output=True, text=True).stdout)
    if set(baseline) != set(saved) or any(baseline[n]['series'] != saved[n]['series'] for n in saved):
        raise ValueError('model trace does not reproduce the saved baseline; do not compare unrelated builds')
    experiment = json.loads(run(*command, '--m3-sram-fetch', capture_output=True, text=True).stdout)
    (output/'experiment.json').write_text(json.dumps(experiment, indent=2)+'\n')
    rows = ['# drDRO: saved L152 SRAM-fetch experiment', '',
            'This replays the recorded M3 instruction stream against saved hardware samples.',
            'It does not connect to or remeasure a board. Default model costs are unchanged.', '',
            '| Region | Actual mean | Default estimate | SRAM-fetch estimate | Experimental upper mean | Actual vs experiment | Samples in −10%..+1% |',
            '|---|---:|---:|---:|---:|---:|---:|']
    for name, measured in hardware['groups'].items():
        samples = experiment[name]['series']
        if len(samples) != len(measured):
            raise ValueError('hardware and replay sample counts differ')
        actual, old, new, upper = mean(measured), mean(s[2] for s in saved[name]['series']), mean(s[2] for s in samples), mean(s[3] for s in samples)
        covered = sum(-10 <= 100*(h-s[2])/s[2] <= 1 for h, s in zip(measured, samples))
        rows.append(f'| {name} | {actual:,.2f} | {old:,.2f} | {new:,.2f} | {upper:,.2f} '
                    f'| {100*(actual-new)/new:+.2f}% | {covered}/{len(samples)} |')
    rows += ['', 'The experiment uses the existing M4F-style charge of one cycle per new SRAM',
             'instruction-fetch word, including straddling Thumb instructions. It stops applying',
             'flash prefetch and flash literal wait states to SRAM addresses. Flash code retains',
             'the M3 flash model. There is no fitted scale factor or per-scenario correction.', '',
             'This is a replay-only candidate, not a new default/plugin model or a load/store-bus',
             'simulation. New L152 movable-PC measurements are still needed to check the local',
             'fetch/stall explanation. A conservative fit to these saved inputs is not a WCET bound.', '']
    (output/'summary.md').write_text('\n'.join(rows))
    inputs = [directory/'benchmark.elf', directory/'benchmark.pcs', directory/'benchmark.out',
              records/'drdro.json', records/'drdro-model.json', HERE/'probe_drdro.py',
              ROOT/'harness/count.py', ROOT/'harness/f411.py', ROOT/'harness/qemu_trace.py']
    (output/'manifest.json').write_text(json.dumps({str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}, indent=2)+'\n')
    print(f'Wrote {output}/summary.md')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--board', choices=PROFILES, default='f446')
    p.add_argument('--group', choices=GROUPS, default='index-accelerate-cap')
    p.add_argument('--sample', type=int, default=0, help='zero-based input within the scenario')
    p.add_argument('--prepare', action='store_true', help='rebuild/upload firmware and collect a model trace')
    p.add_argument('--saved-analysis', action='store_true', help='L152 only: test SRAM fetch replay against saved samples, without hardware')
    p.add_argument('--points', nargs='*', help='up to four shared NAME=SYMBOL+OFFSET points; empty means markers only')
    p.add_argument('--hardware-points', nargs='+', help='override shared points for a different hardware layout')
    p.add_argument('--model-points', nargs='+', help='override shared points for a different model layout')
    p.add_argument('--values', nargs='*', default=[], help='NAME=GDB_EXPRESSION values to snapshot')
    p.add_argument('--output', type=Path)
    p.add_argument('--m3-sram-fetch', action='store_true', help='replay with the experimental M3 SRAM fetch correction')
    a = p.parse_args()
    profile = PROFILES[a.board]
    if a.m3_sram_fetch and a.board != 'l152':
        p.error('--m3-sram-fetch is only for the L152 replay')
    project = ROOT/'examples/drdro-isr'
    model_dir = ROOT/'build/device-model'/a.board/'drdro'
    hardware = project/'.pio/build'/profile['env']/'firmware.elf'
    model = model_dir/'benchmark.elf'
    output_name = 'saved-analysis' if a.saved_analysis else f'{a.group}-{a.sample}'
    output = (a.output or ROOT/'build/device/drdro-probes'/a.board/output_name).resolve()
    output.mkdir(parents=True, exist_ok=True)
    if a.saved_analysis:
        if a.board != 'l152' or a.prepare:
            p.error('--saved-analysis requires l152 and cannot be combined with --prepare')
        saved_sram_analysis(output)
        return
    if a.prepare:
        run(sys.executable, HERE/'run.py', project, '--env', profile['env'],
            '--output', output/'reference-hardware.json')
        tc = toolchain()
        env = dict(os.environ, QB_TOOLCHAIN=str(tc), QB_CC=str(tc/'arm-none-eabi-gcc'),
                   QB_WS=str(profile['ws']), QB_DEVICE_CHECK='1', QB_PC_TRACE=str(model_dir/'benchmark.pcs'))
        run(project/'run.sh', profile['cpu'], model_dir, env=env)
    if not hardware.exists() or not model.with_suffix('.pcs').exists():
        p.error('missing firmware/model PC trace; run once with --prepare')
    sample = group_sample(model.with_suffix('.out').read_text(), a.group, a.sample)
    hardware_points = a.hardware_points if a.hardware_points is not None else a.points
    model_points = a.model_points if a.model_points is not None else a.points
    if hardware_points is None:
        hardware_points = boundary_points(hardware)
    if model_points is None:
        model_points = boundary_points(model)
    if len(hardware_points) > 4 or len(model_points) > 4:
        p.error('use at most four movable points')
    run(sys.executable, HERE/'trim_trace.py', model, model.with_suffix('.pcs'),
        model.with_suffix('.out'), output, '--samples', sample+1)
    command = [sys.executable, HERE/'trace_calls.py', hardware, '--board', a.board,
               '--group', a.group, '--sample', a.sample, '--groups', model.with_suffix('.out'),
               '--verify-image', '--functions', *hardware_points, '--output', output/'hardware.json']
    if a.values:
        command += ['--values', *a.values]
    run(*command)
    command = [sys.executable, ROOT/'harness/count.py', model, '-', output/'first.out',
               '--cpu', profile['cpu'], '--ws', profile['ws'], '--pc-trace', output/'first.pcs',
               '--event-sample', sample, '--event-bands', '--call-events', output/'model.json']
    for point in model_points:
        command += ['--event-symbol', point]
    if a.m3_sram_fetch:
        command += ['--m3-sram-fetch']
    result = run(*command, capture_output=True, text=True)
    replayed = json.loads(result.stdout)
    original = json.loads(model.with_suffix('.json').read_text())[a.group]['series'][a.sample]
    selected = replayed[a.group]['series'][a.sample]
    if (selected[0] != original[0]) or (not a.m3_sram_fetch and selected != original):
        raise ValueError('short replay does not reproduce the original marked input')
    (output/'replayed.json').write_text(result.stdout)
    h, m = (json.loads((output/name).read_text()) for name in ('hardware.json', 'model.json'))
    table = render(h, m)  # Refuse mismatched paths instead of comparing unrelated PCs.
    metadata = dict(board=a.board, group=a.group, group_sample=a.sample, absolute_sample=sample,
                    hardware_elf_sha256=hashlib.sha256(hardware.read_bytes()).hexdigest(),
                    model_elf_sha256=hashlib.sha256(model.read_bytes()).hexdigest(),
                    hardware_points=hardware_points, model_points=model_points,
                    m3_sram_fetch=a.m3_sram_fetch)
    (output/'probe.json').write_text(json.dumps(metadata, indent=2)+'\n')
    report = (f'# drDRO movable-PC probe: {profile["label"]}\n\n'
              f'Scenario `{a.group}`, input {a.sample} (global marked sample {sample}).\n\n'
              'All values are core cycles. Interval Δ is the change in HW − model since the\n'
              'previous event. Hardware timestamps include the begin-marker entry overhead;\n'
              'the model excludes it. Compare internal intervals, not just cumulative offsets.\n\n'
              + ('Experimental M3 SRAM-fetch replay; not the default plugin model.\n\n' if a.m3_sram_fetch else '')
              + table + '\nSRAM points use software BKPTs; flash markers use hardware breakpoints.\n'
              'Internal points are enabled only for the selected input. Earlier begin-marker\n'
              'hits are ignored by GDB but may still halt/resume the core. Halts and step-over can\n'
              'disturb timing, especially at individual instructions. Compare against a\n'
              'marker-only run (`--points`) and uninterrupted reference samples before changing\n'
              'instruction costs. The verified ELF hashes and exact PCs are recorded alongside\n'
              'this report. These fixtures still use fake peripherals.\n')
    (output/'events.md').write_text(report)
    print(table, end='')
    print(f'Wrote {output}/events.md')


if __name__ == '__main__':
    main()
