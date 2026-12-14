#!/usr/bin/env python3
"""Compare marker and step cycles on L431; flashes explicitly supplied test ELFs."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import shutil
import statistics
import struct
import subprocess
import time

from step import gdb_script, write_listing
from sweep import atomic_json
from sweep_report import Image, sha256

CASES = [('flash_empty', 0), ('flash_alu', 128), ('flash_branch', 32), ('flash_store', 90),
         ('ram_empty', 0), ('ram_alu', 128), ('ram_branch', 32), ('ram_store', 90)]
PROFILES = [('l431_80_cache', 80000000, 0x704), ('l431_80_uncached', 80000000, 4),
            ('l431_16_cache', 16000000, 0x700), ('l431_16_uncached', 16000000, 0)]
HERE = Path(__file__).resolve().parent


def function_bytes(elf, address, size):
    data = elf.read_bytes()
    assert data[:6] == b'\x7fELF\x01\x01'
    offset = struct.unpack_from('<I', data, 28)[0]
    stride, count = struct.unpack_from('<HH', data, 42)
    for index in range(count):
        kind, file_offset, vma, _, length, *_ = struct.unpack_from('<8I', data, offset+index*stride)
        if kind == 1 and vma <= address and address+size <= vma+length:
            return data[file_offset+address-vma:file_offset+address-vma+size]
    raise ValueError('function not present in a loadable ELF segment')


def audit(sample, expected, run, done):
    return [f'printf "VALUE {run} %u\\n", check_values[{sample}]',
            f'if check_values[{sample}] != {expected}', 'quit 1', 'end',
            'delete breakpoints', f'hbreak *{done:#x}', 'continue',
            'if bench_results.status != 2 || bench_results.exit_code != 0', 'quit 1', 'end',
            f'printf "AUDIT {run} %u %u\\n", bench_results.status, bench_results.exit_code']


def clock_guard(clock, acr):
    return [f'if SystemCoreClock != {clock} || bench_results.clock_hz != {clock} || '
            f'(*(unsigned int *)0x40022000 & 0x707) != {acr}',
            'echo Unexpected clock or flash settings\\n', 'quit 1', 'end',
            'printf "REGS %u 0x%x 0x%x 0x%x 0x%x\\n", SystemCoreClock, '
            '*(unsigned int *)0x40021000, *(unsigned int *)0x40021008, '
            '*(unsigned int *)0x4002100c, *(unsigned int *)0x40022000']


def run_gdb(script, elf, path):
    path.with_suffix('.gdb').write_text(script)
    with path.with_suffix('.log').open('w') as log:
        process = subprocess.run(['arm-none-eabi-gdb', '-nx', '-q', '-batch', '-x',
                                  str(path.with_suffix('.gdb')), str(elf)],
                                 stdout=log, stderr=subprocess.STDOUT, timeout=360)
    text = path.with_suffix('.log').read_text()
    if process.returncode:
        raise RuntimeError(f'GDB failed: {path.with_suffix(".log")}')
    return text


def flash(elf, output):
    script = '\n'.join(['set pagination off', 'set confirm off', 'target extended-remote :3333',
        'monitor reset halt', 'if (*(unsigned int *)0xe0042000 & 0xfff) != 1077',
        'quit 1', 'end', 'load', f'monitor verify_image {{{elf}}}', 'monitor reset halt',
        'detach', 'quit'])+'\n'
    run_gdb(script, elf, output)


def control_script(image, elf, sample, expected, runs, clock, acr):
    begin, end, done = (image.names[n] for n in ('mark_begin', 'mark_end', 'device_done'))
    commands = ['set pagination off', 'set confirm off', 'set remotetimeout 10',
                'target extended-remote :3333', f'monitor verify_image {{{elf}}}']
    for run in range(runs):
        commands += ['delete breakpoints', 'monitor reset halt', f'hbreak *{begin:#x}',
                     f'ignore $bpnum {sample}', f'hbreak *{done:#x}', 'continue',
                     f'if $pc != {begin:#x}', 'quit 1', 'end']+clock_guard(clock, acr)
        commands += ['set $origin = *(unsigned int *)0xe0001004', 'delete breakpoints',
                     f'hbreak *{end:#x}', 'continue', f'if $pc != {end:#x}', 'quit 1', 'end',
                     f'printf "CONTROL {run} %u\\n", (unsigned int)(*(unsigned int *)0xe0001004 - $origin)']
        commands += audit(sample, expected, run, done)
    return '\n'.join(commands+['delete breakpoints', 'detach', 'quit'])+'\n'


def write_report(output, plan):
    rows = []
    for profile in plan['profiles']:
        for case in profile['cases']:
            if not case.get('steps'):
                continue
            normal = statistics.median(case['controls'])
            stepped = statistics.median(case['steps'])
            rows.append(f'<tr><td>{profile["name"]}</td><td>{case["name"]}</td>'
                        f'<td>{normal:g}</td><td>{stepped:g}</td><td>{stepped-normal:+g}</td>'
                        f'<td>{case["kernel_cycles"][0]}</td></tr>')
    html = '''<!doctype html><html><meta charset="utf-8"><title>L431 timing checks</title>
<style>body{font:15px system-ui;margin:2rem}table{border-collapse:collapse}td,th{border:1px solid #aaa;padding:.4rem;text-align:right}td:first-child,td:nth-child(2){text-align:left}</style>
<h1>L431: marker versus single-step checks</h1>
<p>Raw cycles, no correction. Same external 8 MHz source, PLL to 80 or 16 MHz; four or zero flash wait states. Cache profiles enable/disable flash I/D caches and prefetch together.</p>
<p>Flash/SRAM kernel pairs have identical instruction bytes. ALU: 128 unrolled increments. Branch: 32 loop iterations with a forward branch and conditional back edge. Store: 128 SRAM writes, DSB, then readback. Empty kernels measure wrapper overhead. Every trial checks the expected result and the complete fixture's successful exit.</p>
<p>These are whole marker intervals, including the common C wrapper. Kernel-step cycles exclude the wrapper. Compare nonempty minus matching empty intervals to reduce wrapper costs; that subtraction compares independently measured durations, not timestamps from different resets.</p>
<table><tr><th>Profile</th><th>Case</th><th>Marker median</th><th>Stepped median</th><th>Step − marker</th><th>Kernel steps, cycles</th></tr>'''+''.join(rows)+'</table><p><a href="plan.json">Full data and progress</a></p></html>'
    (output/'index.html').write_text(html)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True, help='examples/cyccnt-checks/.pio/build')
    parser.add_argument('--output', type=Path, required=True, help='new directory')
    parser.add_argument('--runs', type=int, default=3)
    parser.add_argument('--restore', type=Path, help='restore and verify this ELF after the experiment')
    args = parser.parse_args()
    if args.runs <= 0:
        parser.error('runs must be positive')
    output = args.output.resolve(); output.mkdir(parents=True, exist_ok=False)
    shutil.copy2(HERE/'step_gdb.py', output/'step_gdb.py')
    plan = dict(status='preparing', runs=args.runs, profiles=[], semantics='raw marker and step cycles; no subtraction')
    prepared = []
    for name, clock, acr in PROFILES:
        folder = output/name; folder.mkdir()
        elf = folder/'firmware.elf'; shutil.copy2(args.build/name/'firmware.elf', elf)
        image = Image(elf)
        (folder/'disassembly.txt').write_text(subprocess.check_output(['arm-none-eabi-objdump','-d',str(elf)],text=True))
        symbols = {}
        for line in subprocess.check_output(['arm-none-eabi-nm','-S',str(elf)],text=True).splitlines():
            parts = line.split()
            if len(parts) == 4:
                symbols[parts[3]] = (int(parts[0],16)&~1, int(parts[1],16))
        pairs = {}
        for kind in ('empty','alu','branch','store'):
            a = function_bytes(elf, *symbols['check_flash_'+kind])
            b = function_bytes(elf, *symbols['check_ram_'+kind])
            if a != b:
                raise ValueError(f'{name}: flash/RAM {kind} bytes differ')
            pairs[kind] = hashlib.sha256(a).hexdigest()
        entry = dict(name=name, clock_hz=clock, expected_flash_acr=acr,
                     elf_sha256=sha256(elf), matching_kernel_sha256=pairs, cases=[])
        plan['profiles'].append(entry); prepared.append((folder,elf,image,symbols,entry))
    atomic_json(output/'plan.json',plan)
    server = None
    try:
        with (output/'openocd.log').open('w') as log:
            server = subprocess.Popen(['openocd','-f','interface/stlink.cfg','-f','target/stm32l4x.cfg',
                                       '-c','reset_config none'],stdout=log,stderr=subprocess.STDOUT)
            time.sleep(1)
            if server.poll() is not None:
                raise RuntimeError('OpenOCD exited; see openocd.log')
            for folder,elf,image,symbols,profile in prepared:
                plan.update(status='running', current_profile=profile['name'])
                atomic_json(output/'plan.json',plan)
                print('Flashing',profile['name'],flush=True);flash(elf,folder/'flash')
                begin,end,done=(image.names[n] for n in ('mark_begin','mark_end','device_done'))
                for sample,(name,expected) in enumerate(CASES):
                    case_dir=folder/name;case_dir.mkdir()
                    shutil.copy2(folder/'disassembly.txt',case_dir/'disassembly.txt')
                    case=dict(name=name,sample=sample,expected=expected,controls=[],steps=[],kernel_cycles=[],kernel_histograms=[])
                    profile['cases'].append(case)
                    script=control_script(image,elf,sample,expected,args.runs,profile['clock_hz'],profile['expected_flash_acr'])
                    text=run_gdb(script,elf,case_dir/'control')
                    case['controls']=[int(v) for _,v in re.findall(r'^CONTROL (\d+) (\d+)$',text,re.M)]
                    if len(case['controls'])!=args.runs or len(re.findall(r'^AUDIT ',text,re.M))!=args.runs:
                        raise RuntimeError('missing completed control/audit')
                    print(profile['name'],name,'controls',case['controls'],flush=True)
                    for run in range(args.runs):
                        script=gdb_script(elf,case_dir,begin,end,done,'l431',sample,run,2048)
                        script=script.replace(f'sys.path.insert(0, {str(case_dir)!r})',f'sys.path.insert(0, {str(output)!r})')
                        script=script.replace('delete breakpoints\npython\n','\n'.join(clock_guard(profile['clock_hz'],profile['expected_flash_acr']))+'\ndelete breakpoints\npython\n')
                        script=script.replace('end\ndetach\nquit\n','end\n'+'\n'.join(audit(sample,expected,run,done))+'\ndetach\nquit\n')
                        text=run_gdb(script,elf,case_dir/f'step-{run:03d}')
                        match=re.search(rf'^STEP_DONE {run} (\d+) (\d+)$',text,re.M)
                        if not match or f'AUDIT {run} 2 0' not in text:
                            raise RuntimeError('missing completed step/audit')
                        case['steps'].append(int(match[2]))
                        stops=[json.loads(line) for line in (case_dir/'steps.jsonl').read_text().splitlines()]
                        start,length=symbols['check_'+name]
                        selected=[r for r in stops if r['run']==run and r['previous_pc'] is not None and start<=r['previous_pc']<start+length]
                        case['kernel_cycles'].append(sum(r['step_cycles'] for r in selected))
                        counts=Counter()
                        for r in selected:
                            instruction=image.insns[r['previous_pc']]
                            counts[(instruction['mnemonic'],r['step_cycles'])]+=1
                        case['kernel_histograms'].append([dict(mnemonic=mn,cycles=cycles,count=count) for (mn,cycles),count in sorted(counts.items())])
                        write_listing(case_dir)
                        atomic_json(output/'plan.json',plan);write_report(output,plan)
                        print(profile['name'],name,f'step {run}:',match[1],match[2],flush=True)
            if args.restore:
                print('Restoring',args.restore,flush=True)
                flash(args.restore.resolve(),output/'restore')
                plan['restored_elf_sha256']=sha256(args.restore)
            plan['status']='complete'
    except BaseException as error:
        plan.update(status='failed',error=str(error));raise
    finally:
        if server is not None:
            server.terminate()
            try:server.wait(timeout=10)
            except subprocess.TimeoutExpired:server.kill();server.wait()
        atomic_json(output/'plan.json',plan);write_report(output,plan)


if __name__=='__main__':
    main()
