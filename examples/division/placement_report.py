#!/usr/bin/env python3
"""Verify identical flash/SRAM kernel bytes and summarize their added costs."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess

KINDS = ('divide', 'alu16', 'alu32', 'branch', 'literal')
PAIRS = ((1, 1), (255, 3), (65535, 7), (0xffffffff, 3))


def verify(elf):
    blob = elf.read_bytes()
    if blob[:6] != b'\x7fELF\x01\x01':
        raise ValueError('expected a little-endian ELF32 image')
    header = struct.unpack_from('<16sHHIIIIIHHHHHH', blob)
    segments = [struct.unpack_from('<8I', blob, header[5]+i*header[9]) for i in range(header[10])]

    def memory(address, size):
        for kind, offset, virtual, _, length, _, _, _ in segments:
            if kind == 1 and virtual <= address and address+size <= virtual+length:
                start = offset+address-virtual
                return blob[start:start+size]
        raise ValueError(f'no file-backed load segment at {address:#x}')

    names = {}
    for line in subprocess.check_output(['arm-none-eabi-nm', '-S', '--defined-only', str(elf)], text=True).splitlines():
        fields = line.split()
        if len(fields) == 4:
            names[fields[3]] = int(fields[0], 16), int(fields[1], 16)
    result = {}
    for kind in KINDS:
        pair, bodies = {}, []
        for place in ('flash', 'ram'):
            address, size = names[f'place_{place}_{kind}']
            if (place == 'ram') != (0x20000000 <= address < 0x40000000):
                raise ValueError('kernel is not in its intended memory region')
            body = memory(address, size)
            if kind == 'literal':
                literal = memory((address+size+3) & ~3, 4)
                if literal != struct.pack('<I', 0x13579bdf):
                    raise ValueError('literal pool differs from fixture input')
                body += literal
            pair[place] = dict(address=address, size=size, sha256=hashlib.sha256(body).hexdigest())
            bodies.append(body)
        if bodies[0] != bodies[1]:
            raise ValueError(f'{kind}: flash/SRAM kernel bytes differ')
        result[kind] = pair
    return dict(elf=str(elf.resolve()), elf_sha256=hashlib.sha256(blob).hexdigest(), kernels=result)


def render(comparison):
    groups = {group['name']: group['inputs'] for group in comparison['groups']}
    lines = ['# Flash versus SRAM', '',
        'Added cycles per iteration: subtract each placement\'s zero-repeat case.',
        'Each cell shows the one-repeat / four-repeat result; raw counts remain in comparison.json.', '',
        '| Kernel | Arguments | Flash HW | SRAM HW | Flash model | SRAM model |',
        '|---|---|---:|---:|---:|---:|']
    for kind in KINDS:
        for pair, (n, d) in enumerate(PAIRS if kind == 'divide' else PAIRS[:1]):
            columns = []
            for field in ('hardware_median', 'model'):
                for place in ('flash', 'sram'):
                    rows = groups[f'{place}-{kind}']
                    if len(rows) != 12 or [row['input'] for row in rows] != list(range(12)):
                        raise ValueError('placement samples do not match the fixture')
                    baseline = rows[pair][field]
                    columns.append(' / '.join(f'{(rows[start+pair][field]-baseline)/repeats:g}'
                                              for repeats, start in ((1, 4), (4, 8))))
            args = f'{n}/{d}' if kind == 'divide' else '—'
            lines.append(f'| {kind} | {args} | '+' | '.join(columns)+' |')
    return '\n'.join(lines)+'\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ('verify', 'report'):
        child = sub.add_parser(command)
        child.add_argument('input', type=Path)
        child.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'verify':
        args.output.write_text(json.dumps(verify(args.input), indent=2)+'\n')
    else:
        text = render(json.loads(args.input.read_text()))
        args.output.write_text(text)
        print(text, end='')


if __name__ == '__main__':
    main()
