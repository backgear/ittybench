#!/usr/bin/env python3
"""Keep a trace prefix through N marked inputs, preserving preceding fetch history."""
import argparse
from pathlib import Path
import struct
import subprocess


def trim(source, destination, end_pc, samples):
    found = 0
    while chunk := source.read(4 * 65536):
        if len(chunk) % 4:
            raise ValueError('truncated PC trace')
        for i, (pc,) in enumerate(struct.iter_unpack('<I', chunk)):
            if pc == end_pc:
                found += 1
                if found == samples:
                    destination.write(chunk[:4*(i+1)])
                    return
        destination.write(chunk)
    raise ValueError(f'only {found} completed inputs in trace')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('elf', type=Path)
    p.add_argument('trace', type=Path)
    p.add_argument('log', type=Path)
    p.add_argument('directory', type=Path)
    p.add_argument('--samples', type=int, default=1)
    a = p.parse_args()
    if a.samples <= 0:
        p.error('--samples must be positive')
    end = None
    for line in subprocess.check_output(['arm-none-eabi-nm', str(a.elf)], text=True).splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[2] == 'mark_end':
            end = int(parts[0], 16) & ~1
    if end is None:
        p.error('ELF has no mark_end')
    groups, remaining = [], a.samples
    for line in a.log.read_text().splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        name, count = line.split()
        n = min(remaining, int(count))
        groups.append(f'{name} {n}\n')
        remaining -= n
        if not remaining:
            break
    if remaining:
        p.error('not enough inputs in workload log')
    a.directory.mkdir(parents=True, exist_ok=True)
    with a.trace.open('rb') as source, (a.directory/'first.pcs').open('wb') as destination:
        trim(source, destination, end, a.samples)
    (a.directory/'first.out').write_text(''.join(groups))
    print(f'Wrote {a.samples} inputs to {a.directory}; retained prefix fetch history')


if __name__ == '__main__':
    main()
