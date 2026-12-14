#!/usr/bin/env python3
"""Reset to one fixture input, then log PC and CYCCNT after every GDB stepi."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time

from sweep import BOARDS, atomic_json, breakpoint, code_symbols, dap_id, instructions, openocd_command


HERE = Path(__file__).resolve().parent


def gdb_script(elf, output, begin, end, done, board, sample, run, max_steps):
    _, device_id, id_address = BOARDS[board]
    config = dict(run=run, begin=begin, end=end, done=done, max_steps=max_steps,
                  halt_check_seconds=0.1, steps=str(output/'steps.jsonl'),
                  halt_log=str(output/f'halt-check-{run:03d}.json'))
    commands = ['set pagination off', 'set confirm off', 'set remotetimeout 10',
                'set range-stepping off', 'target extended-remote :3333', 'monitor reset halt',
                f'if (*(unsigned int *){id_address:#x} & 0xfff) != {device_id}',
                'echo Wrong device for selected board\\n', 'quit 1', 'end',
                f'monitor verify_image {{{elf}}}',
                f'{breakpoint(begin)} *{begin:#x}', f'ignore 1 {sample}',
                f'{breakpoint(done)} *{done:#x}', 'continue',
                f'if $pc != {begin:#x}', 'echo Fixture ended before selected input\\n',
                'quit 1', 'end', 'delete breakpoints', 'python',
                'import sys, json', f'sys.path.insert(0, {str(output)!r})',
                # The builtin module also works when distro GDB Python helper
                # files do not match the installed debugger binary.
                'import _gdb as gdb', 'from step_gdb import collect',
                f'collect(gdb, json.loads({json.dumps(config)!r}))',
                'end', 'detach', 'quit']
    return '\n'.join(commands)+'\n'


def write_listing(output):
    assembly = {}
    for line in (output/'disassembly.txt').read_text().splitlines():
        match = re.match(r'^\s*([0-9a-f]+):\s+(?:[0-9a-f]{4}\s+){1,2}(\S+.*)', line)
        if match and not match[2].startswith('.'):
            assembly[int(match[1], 16)] = ' '.join(match[2].split())
    with (output/'steps.tsv.tmp').open('w', newline='') as stream:
        writer = csv.writer(stream, delimiter='\t')
        writer.writerow(['run', 'step', 'stop_pc', 'cyccnt', 'cycles', 'previous_pc',
                         'raw_step_cycles', 'previous_instruction', 'kind'])
        path = output/'steps.jsonl'
        if path.exists():
            for line in path.read_text().splitlines():
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    break  # An interrupted write is preserved in the JSONL.
                previous = row['previous_pc']
                writer.writerow([row['run'], row['index'], f"{row['pc']:#x}", row['cyccnt'],
                                 row['cycles'], f'{previous:#x}' if previous is not None else '',
                                 row['step_cycles'], assembly.get(previous, ''), row['kind']])
    (output/'steps.tsv.tmp').replace(output/'steps.tsv')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf', type=Path, help='already uploaded device ELF')
    parser.add_argument('--board', choices=BOARDS, default='l152')
    parser.add_argument('--dap-id', type=dap_id, help='explicit OpenOCD CPUTAPID override')
    parser.add_argument('--sample', type=int, default=0)
    parser.add_argument('--begin', default='mark_begin')
    parser.add_argument('--end', default='mark_end')
    parser.add_argument('--done', default='device_done')
    parser.add_argument('--runs', type=int, default=1, help='reset-separated full repetitions')
    parser.add_argument('--max-steps', type=int, default=100000)
    parser.add_argument('--timeout', type=float, default=28800, help='whole-run seconds; default 8 hours')
    parser.add_argument('--output', type=Path, required=True, help='new output directory')
    parser.add_argument('--plan-only', action='store_true')
    args = parser.parse_args()
    if args.sample < 0 or min(args.runs, args.max_steps, args.timeout) <= 0:
        parser.error('sample must be nonnegative; counts and timeout must be positive')
    elf = args.elf.resolve()
    disassembly = subprocess.check_output(['arm-none-eabi-objdump', '-d', str(elf)], text=True)
    symbols = code_symbols(subprocess.check_output(
        ['arm-none-eabi-nm', '-n', '--defined-only', str(elf)], text=True), instructions(disassembly))
    names = {name: pc for pc, aliases in symbols.items() for name in aliases}
    if any(name not in names for name in (args.begin, args.end, args.done)):
        parser.error('ELF lacks a requested begin/end/done code symbol')
    begin, end, done = (names[name] for name in (args.begin, args.end, args.done))
    if len({begin, end, done}) != 3:
        parser.error('begin, end, and done must be distinct')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    snapshot = output/'firmware.elf'
    snapshot.write_bytes(elf.read_bytes())
    (output/'step_gdb.py').write_bytes((HERE/'step_gdb.py').read_bytes())
    (output/'disassembly.txt').write_text(disassembly)
    metadata = dict(elf=str(elf), elf_sha256=hashlib.sha256(snapshot.read_bytes()).hexdigest(),
                    step_code_sha256=hashlib.sha256((output/'step_gdb.py').read_bytes()).hexdigest(),
                    board=args.board, dap_id=args.dap_id, sample=args.sample, begin=begin, end=end, done=done,
                    runs=args.runs, max_steps=args.max_steps,
                    semantics='step_cycles belongs to previous_pc; includes debug-step disturbance',
                    status='planned', completed_runs=0)
    atomic_json(output/'plan.json', metadata)
    for run in range(args.runs):
        (output/f'run-{run:03d}.gdb').write_text(
            gdb_script(snapshot, output, begin, end, done, args.board, args.sample, run, args.max_steps))
    if args.plan_only:
        print(f'Wrote {output}/plan.json; no hardware connection')
        return
    server = None
    try:
        with (output/'openocd.log').open('w') as log:
            server = subprocess.Popen(openocd_command(args.board, args.dap_id),
                                      stdout=log, stderr=subprocess.STDOUT)
            time.sleep(1)
            if server.poll() is not None:
                raise RuntimeError((output/'openocd.log').read_text())
            for run in range(args.runs):
                metadata.update(status='running', current_run=run)
                atomic_json(output/'plan.json', metadata)
                print(f'Run {run+1}/{args.runs}: resetting and stepping input {args.sample}', flush=True)
                with (output/f'run-{run:03d}.log').open('w') as raw:
                    process = subprocess.run(['arm-none-eabi-gdb', '-nx', '-q', '-batch', '-x',
                                              str(output/f'run-{run:03d}.gdb'), str(snapshot)],
                                             stdout=raw, stderr=subprocess.STDOUT, timeout=args.timeout)
                text = (output/f'run-{run:03d}.log').read_text()
                done_match = re.search(rf'^STEP_DONE {run} (\d+) (\d+)$', text, re.M)
                if process.returncode or not done_match:
                    raise RuntimeError(f'single-step run {run} failed; see run-{run:03d}.log')
                metadata.update(completed_runs=run+1)
                atomic_json(output/'plan.json', metadata)
                write_listing(output)
                print(f'Run {run+1}: {done_match[1]} steps; {done_match[2]} raw cycles', flush=True)
        metadata.update(status='complete')
    except BaseException as error:
        metadata.update(status='interrupted' if isinstance(error, KeyboardInterrupt) else 'failed',
                        error=str(error))
        raise
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
        atomic_json(output/'plan.json', metadata)
        write_listing(output)


if __name__ == '__main__':
    main()
