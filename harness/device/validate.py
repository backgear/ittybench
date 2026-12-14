#!/usr/bin/env python3
"""Measure all fixtures through GDB and regenerate per-board timing records."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from compare import render, PROFILES
from example_reports import ROOT, publish

HERE = Path(__file__).resolve().parent
DEFAULT = ROOT/'docs/measurements/l152'


def run(*args, **kwargs):
    print('+', ' '.join(map(str, args)), flush=True)
    return subprocess.run(list(map(str, args)), check=True, cwd=ROOT, **kwargs)


def toolchain():
    packages = Path.home()/'.platformio/packages'
    for directory in packages.glob('toolchain-gccarmnoneeabi*'):
        metadata = directory/'package.json'
        if metadata.exists() and json.loads(metadata.read_text())['version'] == '1.120301.0':
            return directory/'bin'
    raise RuntimeError('PlatformIO GCC 12.3.1 package not found after building firmware')


def check_returns(elf):
    symbols = {}
    for line in subprocess.check_output(['arm-none-eabi-nm', str(elf)], text=True).splitlines():
        fields = line.split()
        if len(fields) == 3:
            symbols[fields[2]] = int(fields[0], 16) & ~1
    for name, offset in [('CopyPlan', 0x3e), ('Append', 0x24c), ('InRange', 0xae)]:
        pc = symbols[name] + offset
        dis = subprocess.check_output(['arm-none-eabi-objdump', '-d',
            f'--start-address={pc}', f'--stop-address={pc+4}', str(elf)], text=True)
        if not re.search(r'\b(?:pop|ldmia)(?:\.w)?\s+.*\bpc\b|\bbx\s+lr\b', dis):
            raise ValueError(f'{elf}: {name}+{offset:#x} is no longer a return; inspect disassembly')


def spot_checks(stage, model):
    hardware = ROOT/'examples/servo-isr/after/.pio/build/m3/firmware.elf'
    check_returns(hardware)
    check_returns(model)
    probe = stage/'probe'
    run(sys.executable, HERE/'trim_trace.py', model, model.with_suffix('.pcs'),
        model.with_suffix('.out'), probe)
    for name, points, scope in [
        ('after-spotcheck', ['CopyPlan', 'CopyPlan+0x3e', 'Append', 'Append+0x24c'], False),
        ('after-inrange', ['InRange', 'InRange+0xae'], True),
    ]:
        args = [sys.executable, HERE/'trace_calls.py', hardware, '--functions', *points,
                '--output', stage/f'{name}-hardware.json']
        if scope:
            args += ['--scope', 'Append', '--scope-end', 'Append+0x24c', '--calls', '1', '7']
        run(*args)
        symbols = ['Append', 'Append+0x24c', *points] if scope else points
        args = [sys.executable, ROOT/'harness/count.py', model, '-', probe/'first.out',
                '--ws', '1', '--pc-trace', probe/'first.pcs', '--event-bands',
                '--call-events', stage/f'{name}-model.json']
        for symbol in symbols:
            args += ['--event-symbol', symbol]
        result = run(*args, capture_output=True, text=True)
        first = json.loads(result.stdout)['random-short-retarget-after']['series'][0]
        saved = json.loads((stage/'after-model.json').read_text())['random-short-retarget-after']['series'][0]
        if first != saved:
            raise ValueError('short replay differs from saved model; rerun without --reuse-models')
    shutil.rmtree(probe)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--board', choices=PROFILES, default='l152')
    p.add_argument('--reuse-models', action='store_true', help='reuse saved model series; hardware still reruns')
    p.add_argument('--render-only', action='store_true', help='regenerate Markdown from saved records only')
    a = p.parse_args()
    profile = PROFILES[a.board]
    destination = DEFAULT.parent/a.board
    if a.render_only:
        (destination/'README.md').write_text(render(destination, a.board))
        publish()
        return
    required = ['pio', 'openocd', 'arm-none-eabi-gdb', 'arm-none-eabi-nm',
                'arm-none-eabi-objdump', 'arm-none-eabi-readelf']
    if not a.reuse_models:
        required += ['qemu-system-arm', 'cc', 'pkg-config']
    missing = [name for name in required if not shutil.which(name)]
    if missing:
        p.error('missing commands: ' + ', '.join(missing))
    build = ROOT/'build/device'
    build.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat()
    with tempfile.TemporaryDirectory(prefix='validate-', dir=build) as tmp:
        stage = Path(tmp)
        for fixture, project in [
            ('before', 'servo-isr/before'),
            ('after', 'servo-isr/after'),
            ('drdro', 'drdro-isr'),
        ]:
            run(sys.executable, HERE/'run.py', ROOT/'examples'/project,
                '--env', profile['env'], '--output', stage/f'{fixture}.json')
            model_output = ROOT/'build/device-model'/a.board/fixture
            if not a.reuse_models:
                tc = toolchain()
                env = dict(os.environ, QB_CPU=profile['cpu'], QB_WS=str(profile['ws']), QB_TOOLCHAIN=str(tc),
                           QB_CC=str(tc/'arm-none-eabi-gcc'), QB_DEVICE_CHECK='1')
                env.pop('QB_PC_TRACE', None)
                if fixture == 'drdro' or (a.board == 'l152' and fixture == 'after'):
                    env['QB_PC_TRACE'] = str(model_output/'benchmark.pcs')
                script = ROOT/'examples'/project/'run.sh'
                run(script, *([profile['cpu']] if fixture == 'drdro' else []), model_output, env=env)
            for source_name, suffix in [('benchmark.json', 'json'), ('report.md', 'md'),
                                        ('manifest.json', 'manifest.json')]:
                filename = f'{fixture}-model-manifest.json' if suffix == 'manifest.json' else f'{fixture}-model.{suffix}'
                source = destination/filename if a.reuse_models else model_output/source_name
                if source.exists():
                    shutil.copyfile(source, stage/filename)
                elif suffix != 'manifest.json':
                    raise FileNotFoundError(source)
            if fixture == 'after' and a.board == 'l152':
                spot_checks(stage, model_output/'benchmark.elf')
            if fixture == 'drdro':
                for group in ('disabled', 'index-accelerate-cap'):
                    run(sys.executable, HERE/'probe_drdro.py', '--board', a.board, '--group', group,
                        '--output', stage/'drdro-probes'/group)
        (stage/'validation.json').write_text(json.dumps(dict(
            started_utc=started, finished_utc=datetime.now(timezone.utc).isoformat(),
            models_reused=a.reuse_models, hardware=profile['label'] + ', ST-LINK/GDB',
            command=[sys.executable, *sys.argv]), indent=2)+'\n')
        # Render first: failed measurements or mismatched probes must not publish tables.
        (stage/'README.md').write_text(render(stage, a.board))
        from example_reports import render_board
        for project in ('servo-isr', 'drdro-isr'):
            render_board(stage, project, a.board)
        destination.mkdir(parents=True, exist_ok=True)
        for source in stage.iterdir():
            if source.is_dir():
                shutil.copytree(source, destination/source.name, dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns('*.pcs'))
            else:
                shutil.copyfile(source, destination/source.name)
    publish()
    print('Updated both examples/*/TIMINGS.md and the root measurement summary.')


if __name__ == '__main__':
    main()
