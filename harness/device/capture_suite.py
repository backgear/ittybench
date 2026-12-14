#!/usr/bin/env python3
"""Capture H723 calibration inputs without importing or modifying a cost model."""
import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import time

from step import gdb_script, write_listing
from sweep import BOARDS, atomic_json
from sweep_report import Image, sha256

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
JOBS = [
    ('drdro', 'drdro-isr', 'h723_calibration', 512, 320,
     [0,64,128,160,168,192,224,232,256,288,296]),
    ('g2-bezier', 'g2-bezier', 'h723', 2048, 1992,
     [0,7,16,31,498,514,996,1012,1494,1510]),
    ('g2-dda', 'g2-dda', 'h723', 1024, 768,
     [0,64,128,192,256,320,384,448,512,576,640,704]),
]


def run_gdb(script, elf, prefix, timeout=900):
    prefix.with_suffix('.gdb').write_text(script)
    with prefix.with_suffix('.log').open('w') as log:
        result = subprocess.run(['arm-none-eabi-gdb','-nx','-q','-batch','-x',
            str(prefix.with_suffix('.gdb')),str(elf)],stdout=log,stderr=subprocess.STDOUT,timeout=timeout)
    if result.returncode:
        raise RuntimeError(f'GDB failed: {prefix.with_suffix(".log")}')
    return prefix.with_suffix('.log').read_text()


def header(board='h723'):
    _, device_id, address = BOARDS[board]
    return ['set pagination off','set confirm off','set remotetimeout 10',
            'target extended-remote :3333','monitor reset halt',
            f'if (*(unsigned int *){address:#x} & 0xfff) != {device_id}',
            f'echo Expected {board}\\n','quit 1','end']


def flash(elf, prefix, board='h723'):
    # Write ELF load segments, including alignment padding. GDB's `load`
    # writes sections only, leaving erased gaps that verify_image rejects.
    run_gdb('\n'.join(header(board)+[f'monitor flash write_image erase {{{elf}}}',f'monitor verify_image {{{elf}}}',
                                'monitor reset halt','detach','quit'])+'\n',elf,prefix)


def check_audit(count, board='h723'):
    audit = ['if bench_results.status != 2 || bench_results.exit_code != 0 || '
             f'bench_results.count != {count}', 'echo Fixture audit failed\\n','quit 1','end']
    if board != 'h723':
        clock_check = 'bench_results.clock_hz != 8000000' if board == 'f103' else 'bench_results.clock_hz == 0'
        return audit + [f'if {clock_check}', 'echo Unexpected clock\\n', 'quit 1', 'end']
    return audit + [
            'if bench_results.clock_hz != 64000000 || (*(unsigned int *)0xe000ed14 & 0x30000) != 0x30000',
            'echo Unexpected H723 clock/cache setup\\n','quit 1','end',
            'printf "AUDIT %u %u %u %u 0x%x 0x%x\\n", bench_results.status, '
            'bench_results.exit_code, bench_results.clock_hz, bench_results.count, '
            '*(unsigned int *)0xe000ed14, *(unsigned int *)0x52002000']


def normal_runs(folder, elf, image, capacity, count, runs, board='h723'):
    if not 0 < count <= capacity or runs <= 0:
        raise ValueError('positive count/runs and sufficient capacity are required')
    done = image.names['device_done']
    script = header(board)+[f'monitor verify_image {{{elf}}}']
    for run in range(runs):
        dump = folder/f'normal-{run:03d}.bin'
        script += ['delete breakpoints','monitor reset halt',f'hbreak *{done:#x}','continue']
        script += check_audit(count, board)
        script += ['set $dump_start = (char*)&bench_results',
                   'set $dump_end = $dump_start + sizeof(bench_results)',
                   f'dump binary memory {dump} $dump_start $dump_end']
    run_gdb('\n'.join(script+['delete breakpoints','detach','quit'])+'\n',elf,folder/'normal')
    results = []
    for run in range(runs):
        blob = (folder/f'normal-{run:03d}.bin').read_bytes()
        if len(blob) != 24+capacity*4+1024:
            raise ValueError('bench_results layout disagrees with capacity')
        status,code,clock,n,overhead,used=struct.unpack_from('<6I',blob)
        if n > capacity or used >= 1024:
            raise ValueError('normal sample array or audit log exceeds capacity')
        cycles=list(struct.unpack_from(f'<{n}I',blob,24))
        log=blob[24+capacity*4:24+capacity*4+min(used,1024)].decode()
        groups=[];offset=0
        for name,number in re.findall(r'^(\S+) (\d+)$',log,re.M):
            length=int(number);groups.append(dict(name=name,start=offset,count=length));offset+=length
        if offset!=count or status!=2 or code or n!=count:
            raise ValueError('normal capture has incomplete groups or failed audit')
        result=dict(run=run,status=status,exit_code=code,clock_hz=clock,count=n,
                    overhead_cycles=overhead,overhead_subtracted=False,cycles=cycles,groups=groups,log=log)
        atomic_json(folder/f'normal-{run:03d}.json',result);results.append(result)
    atomic_json(folder/'normal.json',dict(runs=results,
        semantics='uninterrupted self-timing inside device_begin/device_end; raw, no subtraction'))
    return results


def marker_controls(folder, elf, image, sample, total, runs):
    begin,end,done=(image.names[n] for n in ('mark_begin','mark_end','device_done'))
    commands=header()+[f'monitor verify_image {{{elf}}}']
    for run in range(runs):
        commands += ['delete breakpoints','monitor reset halt',f'hbreak *{begin:#x}',
            f'ignore $bpnum {sample}',f'hbreak *{done:#x}','continue',
            f'if $pc != {begin:#x}','quit 1','end',
            'set $origin = *(unsigned int *)0xe0001004','delete breakpoints',f'hbreak *{end:#x}',
            'continue',f'if $pc != {end:#x}','quit 1','end',
            f'printf "CONTROL {run} %u\\n", (unsigned int)(*(unsigned int *)0xe0001004 - $origin)',
            'delete breakpoints',f'hbreak *{done:#x}','continue']+check_audit(total)
    text=run_gdb('\n'.join(commands+['delete breakpoints','detach','quit'])+'\n',elf,folder/'controls')
    values=[int(cycles) for _,cycles in re.findall(r'^CONTROL (\d+) (\d+)$',text,re.M)]
    if len(values)!=runs:
        raise RuntimeError('incomplete marker controls')
    controls=dict(board='h723',sample=sample,elf_sha256=sha256(elf),begin=begin,end=end,
                  semantics='raw marker-to-marker; no interior probes; reset per repeat',
                  runs=[dict(run=i,cycles=value) for i,value in enumerate(values)])
    atomic_json(folder/'controls.json',controls)
    return values


def report(output, plan):
    lines=['# H723 calibration captures','',
           'No cost model is imported or edited. All cycle values are raw.',
           'Normal runs use firmware self-timing; marker controls and stepping use marker-entry endpoints.',
           'Those boundaries differ: do not silently mix their totals or subtract the startup overhead.', '',
           '| Fixture | Group | Inputs | Raw normal mean, run 0 |', '|---|---|---:|---:|']
    for job in plan['jobs']:
        if not job.get('normal_complete'):
            continue
        data=json.loads((output/job['name']/'normal-000.json').read_text())
        for group in data['groups']:
            values=data['cycles'][group['start']:group['start']+group['count']]
            lines.append(f"| {job['name']} | {group['name']} | {len(values)} | {sum(values)/len(values):.2f} |")
    lines += ['', '| Fixture | Input | Group | Marker repeats | Step totals |', '|---|---:|---|---|---|']
    for job in plan['jobs']:
        for sample in job.get('captures',[]):
            lines.append(f"| {job['name']} | {sample['sample']} | {sample['group']} | {sample['controls']} | {sample['step_cycles']} |")
    (output/'report.md').write_text('\n'.join(lines)+'\n')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True,help='new directory; flashes H723')
    parser.add_argument('--runs',type=int,default=3)
    args=parser.parse_args()
    if args.runs<=0:parser.error('runs must be positive')
    output=args.output.resolve();output.mkdir(parents=True,exist_ok=False)
    shutil.copy2(HERE/'step_gdb.py',output/'step_gdb.py')
    source=output/'source';source.mkdir()
    for name in ['runtime.c','markers.h','platformio.ini','g2_build.py','system_compiler.py','capture_suite.py','step.py','sweep.py']:
        shutil.copy2(HERE/name,source/name)
    prepared=[];plan=dict(status='preparing',board='h723',runs=args.runs,jobs=[],model_edited=False)
    for name,fixture,environment,capacity,total,samples in JOBS:
        folder=output/name;folder.mkdir();elf=folder/'firmware.elf'
        shutil.copy2(ROOT/'examples'/fixture/'.pio/build'/environment/'firmware.elf',elf)
        shutil.copytree(ROOT/'examples'/fixture,folder/'fixture-source',ignore=shutil.ignore_patterns('.pio','__pycache__'))
        generated=ROOT/'build/device-inputs'/fixture
        if generated.exists():shutil.copytree(generated,folder/'generated')
        image=Image(elf)
        (folder/'disassembly.txt').write_text(subprocess.check_output(['arm-none-eabi-objdump','-d',str(elf)],text=True))
        job=dict(name=name,fixture=fixture,environment=environment,capacity=capacity,total=total,
                 samples=samples,elf_sha256=sha256(elf),normal_complete=False,captures=[])
        plan['jobs'].append(job);prepared.append((folder,elf,image,job))
    atomic_json(output/'plan.json',plan)
    server=None
    try:
        with (output/'openocd.log').open('w') as log:
            server=subprocess.Popen(['openocd','-f','interface/stlink.cfg','-f','target/stm32h7x.cfg',
                                     '-c','reset_config none'],stdout=log,stderr=subprocess.STDOUT)
            time.sleep(1)
            if server.poll() is not None:raise RuntimeError('OpenOCD exited')
            for folder,elf,image,job in prepared:
                plan.update(status='normal',current_job=job['name']);atomic_json(output/'plan.json',plan)
                print(job['name'],'flashing for uninterrupted captures',flush=True);flash(elf,folder/'flash-normal')
                results=normal_runs(folder,elf,image,job['capacity'],job['total'],args.runs)
                job['normal_complete']=True
                job['normal_repeats_identical']=all(r['cycles']==results[0]['cycles'] for r in results)
                atomic_json(output/'plan.json',plan);report(output,plan)
                print(job['name'],'normal captures complete;',job['total'],'inputs/run;',
                      'identical:',job['normal_repeats_identical'],flush=True)
            for folder,elf,image,job in prepared:
                plan.update(status='stepping',current_job=job['name']);atomic_json(output/'plan.json',plan)
                flash(elf,folder/'flash-steps')
                normal=json.loads((folder/'normal-000.json').read_text())
                for sample in job['samples']:
                    child=folder/f'sample-{sample:04d}';child.mkdir()
                    shutil.copy2(folder/'disassembly.txt',child/'disassembly.txt')
                    group=next(g['name'] for g in normal['groups'] if g['start']<=sample<g['start']+g['count'])
                    captured=dict(sample=sample,group=group,controls=[],step_cycles=[],steps=[])
                    job['captures'].append(captured)
                    captured['controls']=marker_controls(child,elf,image,sample,job['total'],args.runs)
                    print(job['name'],sample,group,'marker',captured['controls'],flush=True)
                    begin,end,done=(image.names[n] for n in ('mark_begin','mark_end','device_done'))
                    metadata=dict(elf=str(elf),elf_sha256=job['elf_sha256'],board='h723',sample=sample,
                        begin=begin,end=end,done=done,runs=args.runs,completed_runs=0,status='running',
                        semantics='step_cycles belongs to previous_pc; raw; no subtraction')
                    # Make each sample directly consumable by step_report.py.
                    shutil.copy2(elf,child/'firmware.elf')
                    atomic_json(child/'plan.json',metadata)
                    for run in range(args.runs):
                        metadata['current_run']=run;atomic_json(child/'plan.json',metadata)
                        script=gdb_script(child/'firmware.elf',child,begin,end,done,'h723',sample,run,200000)
                        script=script.replace(f'sys.path.insert(0, {str(child)!r})',f'sys.path.insert(0, {str(output)!r})')
                        finish=['delete breakpoints',f'hbreak *{done:#x}','continue']+check_audit(job['total'])
                        script=script.replace('end\ndetach\nquit\n','end\n'+'\n'.join(finish)+'\ndetach\nquit\n')
                        text=run_gdb(script,child/'firmware.elf',child/f'run-{run:03d}')
                        match=re.search(rf'^STEP_DONE {run} (\d+) (\d+)$',text,re.M)
                        if not match or 'AUDIT 2 0 ' not in text:raise RuntimeError('step or whole-fixture audit incomplete')
                        captured['steps'].append(int(match[1]));captured['step_cycles'].append(int(match[2]))
                        metadata['completed_runs']=run+1
                        metadata['status']='complete' if run+1==args.runs else 'running'
                        atomic_json(child/'plan.json',metadata);write_listing(child)
                        atomic_json(output/'plan.json',plan);report(output,plan)
                        print(job['name'],sample,f'step {run}',match[1],match[2],flush=True)
            plan['status']='complete'
    except BaseException as error:
        plan.update(status='failed',error=str(error));raise
    finally:
        if server is not None:
            server.terminate()
            try:server.wait(timeout=10)
            except subprocess.TimeoutExpired:server.kill();server.wait()
        atomic_json(output/'plan.json',plan);report(output,plan)


if __name__=='__main__':
    main()
