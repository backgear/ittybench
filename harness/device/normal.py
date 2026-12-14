#!/usr/bin/env python3
"""Save uninterrupted timings on a controlled board; optionally program an ELF."""
import argparse
from pathlib import Path
import shutil
import subprocess
import time

from capture_suite import flash, header, normal_runs, run_gdb
from sweep import BOARDS, atomic_json, dap_id, openocd_command
from sweep_report import Image, sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf', type=Path)
    parser.add_argument('--board', choices=BOARDS, required=True)
    parser.add_argument('--count', type=int, required=True, help='total marked inputs')
    parser.add_argument('--capacity', type=int, default=512)
    parser.add_argument('--runs', type=int, default=3)
    parser.add_argument('--output', type=Path, required=True, help='new capture directory')
    parser.add_argument('--flash', action='store_true', help='erase/program ELF; no backup or restore')
    parser.add_argument('--dap-id', type=dap_id, help='explicit OpenOCD CPUTAPID override')
    parser.add_argument('--source', type=Path, nargs='+', default=[], help='source files to archive')
    args = parser.parse_args()
    if not 0 < args.count <= args.capacity or args.runs <= 0:
        parser.error('positive count/runs and sufficient capacity are required')
    image = Image(args.elf.resolve())
    if 'device_done' not in image.names:
        parser.error('ELF must include the hardware fixture runtime')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    elf = output/'firmware.elf'
    shutil.copy2(image.path, elf)
    source = output/'source'
    source.mkdir()
    root = Path(__file__).resolve().parents[2]
    paths = [Path(__file__), *[Path(__file__).with_name(name) for name in
             ('capture_suite.py', 'runtime.c', 'markers.h', 'platformio.ini', 'sweep.py', 'sweep_report.py', 'step.py')], *args.source]
    for path in paths:
        path = path.resolve()
        relative = path.relative_to(root) if path.is_relative_to(root) else Path(path.name)
        target = source/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    (output/'disassembly.txt').write_text(subprocess.check_output(
        ['arm-none-eabi-objdump', '-d', str(elf)], text=True))
    command = openocd_command(args.board, args.dap_id) + ['-c', 'adapter speed 1000']
    plan = dict(status='prepared', board=args.board, elf_sha256=sha256(elf),
        count=args.count, capacity=args.capacity, runs=args.runs, flash=args.flash,
        dap_id=args.dap_id, openocd=command,
        source_sha256={str(p.relative_to(source)): sha256(p) for p in source.rglob('*') if p.is_file()})
    atomic_json(output/'plan.json', plan)
    server = None
    try:
        with (output/'openocd.log').open('w') as log:
            server = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
            time.sleep(1)
            if server.poll() is not None:
                raise RuntimeError('OpenOCD exited; see openocd.log')
            identity = header(args.board) + [
                'printf "DEVICE_ID 0x%x\\n", *(unsigned int *)'+hex(BOARDS[args.board][2]),
                'printf "CPUID 0x%x\\n", *(unsigned int *)0xe000ed00']
            run_gdb('\n'.join(identity+['detach', 'quit'])+'\n', elf, output/'identity')
            if args.flash:
                plan['status'] = 'flashing'
                atomic_json(output/'plan.json', plan)
                flash(elf, output/'flash', args.board)
            plan['status'] = 'collecting'
            atomic_json(output/'plan.json', plan)
            results = normal_runs(output, elf, image, args.capacity, args.count, args.runs, args.board)
            plan.update(status='complete', completed_runs=len(results))
            print(f'Saved {len(results)} uninterrupted runs of {args.count} inputs to {output}')
    except BaseException as error:
        plan.update(status='failed', error=str(error))
        raise
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
        atomic_json(output/'plan.json', plan)


if __name__ == '__main__':
    main()
