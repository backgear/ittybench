#!/usr/bin/env python3
"""Match division operands to hardware visits; fit generic magnitude buckets."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import statistics
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import m7


def hardware_visits(folder):
    plan=json.loads((folder/'plan.json').read_text())
    if plan['status']!='complete':raise ValueError(f'incomplete collection: {folder}')
    if hashlib.sha256((folder/'firmware.elf').read_bytes()).hexdigest()!=plan['elf_sha256']:
        raise ValueError(f'firmware hash mismatch: {folder}')
    runs=defaultdict(list)
    with (folder/'steps.tsv').open() as stream:
        for row in csv.DictReader(stream,delimiter='\t'):
            if row['raw_step_cycles'] and row['previous_instruction']:
                runs[int(row['run'])].append(row)
    if len(runs)!=plan['completed_runs'] or len({len(r) for r in runs.values()})!=1:
        raise ValueError(f'incomplete repeated paths: {folder}')
    for rows in zip(*runs.values()):
        if len({(r['previous_pc'],r['previous_instruction']) for r in rows})!=1:
            raise ValueError(f'repeated paths differ: {folder}')
        mn,_,ops=rows[0]['previous_instruction'].partition(' ')
        yield mn.split('.')[0],ops,statistics.median(int(r['raw_step_cycles']) for r in rows)-11


def operand_regions(elf, trace):
    text=subprocess.check_output(['arm-none-eabi-objdump','-d',str(elf)],text=True)
    kinds={int(pc,16):(mn=='sdiv',m7.register_info(mn,ops)[3:]) for pc,mn,ops in re.findall(
        r'^\s*([0-9a-f]+):\s+[0-9a-f]{4} [0-9a-f]{4}\s+(sdiv|udiv)\s+([^\n]+)',text,re.M)}
    symbols=subprocess.check_output(['arm-none-eabi-nm','-n',str(elf)],text=True)
    names={name:int(pc,16) for pc,typ,name in (line.split() for line in symbols.splitlines() if len(line.split())==3)}
    blob=Path(str(trace)+'.divs').read_bytes()
    if len(blob)%12:raise ValueError('truncated division operands')
    events=iter(struct.iter_unpack('<III',blob));regions=[];region=None
    raw=trace.read_bytes()
    if len(raw)%4:raise ValueError('truncated PCs')
    for (pc,) in struct.iter_unpack('<I',raw):
        if pc==names['mark_begin']:region=[]
        elif pc==names['mark_end'] and region is not None:
            regions.append(region);region=None
        if pc in kinds:
            event=next(events)
            if event[0]!=pc:raise ValueError('division operands do not match PC trace')
            if region is not None:region.append((kinds[pc][0],event[1],event[2],*kinds[pc][1]))
    if next(events,None) is not None or region is not None:
        raise ValueError('unconsumed operands or incomplete region')
    return regions


def fit(manifest):
    buckets=defaultdict(list);multiply=defaultdict(list);sources=[]
    for spec in manifest:
        regions=operand_regions(Path(spec['elf']),Path(spec['trace']))
        for sample,folder in spec['samples']:
            observed=[]
            for mn,ops,cycles in hardware_visits(Path(folder)):
                if mn in ('sdiv','udiv'):
                    observed.append((mn=='sdiv',cycles,m7.register_info(mn,ops)[3:]))
                if mn in ('mul','mla','mls','umull','smull','umlal','smlal'):
                    multiply['mul.long' if mn in ('umull','smull','umlal','smlal') else 'mul.short'].append(cycles)
            actual=regions[sample]
            if len(actual)!=len(observed):raise ValueError('division visit counts differ')
            for (signed,n,d,rn,rd),(hw_signed,cycles,hw_regs) in zip(actual,observed):
                if signed!=hw_signed:raise ValueError('division signedness differs')
                if (rn,rd)!=hw_regs:raise ValueError('division operand registers differ')
                buckets[m7.division_key(signed,n,d)].append(cycles)
            sources.append(dict(sample=sample,collection=folder,divisions=len(actual)))
    def summary(values):
        return {str(k):dict(visits=len(v),mean=statistics.mean(v),histogram=dict(sorted(Counter(v).items())))
                for k,v in sorted(values.items())}
    return dict(subtract=11,subtraction_is_assumed=True,
                division=summary(buckets),multiply=summary(multiply),sources=sources)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    result=fit(json.loads(args.manifest.read_text()))
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    for key,row in result['division'].items():print(f"    {key}: {row['mean']:.3f},  # {row['visits']} visits")
    print('multiply:',result['multiply'])


if __name__=='__main__':main()
