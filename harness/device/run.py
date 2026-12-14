#!/usr/bin/env python3
"""Upload a fixture and read its completed SRAM record through ST-LINK/GDB."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import time


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('--env', default='m3', choices=['m3', 'm4f', 'm4f_f446', 'm7', 'm7_h750'])
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--timeout', type=int, default=120)
    a = p.parse_args()
    project = a.project.resolve()
    m7 = a.env in ('m7', 'm7_h750')
    target = 'stm32h7x' if m7 else {'m3': 'stm32l1', 'm4f': 'stm32f4x', 'm4f_f446': 'stm32f4x'}[a.env]
    id_addr = 0x5c001000 if m7 else 0xe0042000
    acr_addr = 0x52002000 if m7 else 0x40023c00
    cfgr_addr = 0x58024410 if m7 else 0x40023808
    expected_id = {'m3': 0x437, 'm4f': 0x431, 'm4f_f446': 0x421,
                   'm7': 0x483, 'm7_h750': 0x450}.get(a.env)
    if expected_id is not None:
        probe = subprocess.check_output(['openocd', '-f', 'interface/stlink.cfg', '-f',
            f'target/{target}.cfg', '-c',
            f'reset_config none; init; halt; echo [mdw {id_addr:#x} 1]; shutdown'],
            text=True, stderr=subprocess.STDOUT)
        found = re.search(rf'{id_addr:#x}:\s+([0-9a-fA-F]+)', probe)
        if not found or (int(found[1], 16) & 0xfff) != expected_id:
            raise SystemExit(f'connected device does not match {a.env}; refusing to flash\n{probe}')
    subprocess.run(['pio', 'run', '-d', str(project), '-e', a.env], check=True)
    elf = project / '.pio/build' / a.env / 'firmware.elf'
    # Keep software-reset policy after the target script, including on F4 boards.
    subprocess.run(['openocd', '-f', 'interface/stlink.cfg', '-f', f'target/{target}.cfg',
                    '-c', f'reset_config none; program {{{elf}}} verify reset exit'], check=True)
    gdb = shutil.which('arm-none-eabi-gdb')
    if not gdb:
        raise SystemExit('arm-none-eabi-gdb required')
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        raw = tmp / 'results.bin'
        commands = tmp / 'read.gdb'
        commands.write_text(f'''set pagination off
set confirm off
target extended-remote localhost:3333
monitor reset halt
hbreak device_done
continue
printf "ITTY_ID %u\\n", *(unsigned int *){id_addr:#x}
printf "ITTY_ACR %u\\n", *(unsigned int *){acr_addr:#x}
printf "ITTY_CFGR %u\\n", *(unsigned int *){cfgr_addr:#x}
printf "ITTY_CCR %u\\n", *(unsigned int *)0xe000ed14
dump binary memory {raw} &bench_results (&bench_results + 1)
detach
quit
''')
        with (tmp / 'openocd.log').open('w') as log:
            server = subprocess.Popen(['openocd', '-f', 'interface/stlink.cfg', '-f',
                                       f'target/{target}.cfg', '-c', 'reset_config none; gdb_port 3333'],
                                      stdout=log, stderr=subprocess.STDOUT)
            try:
                time.sleep(1)
                if server.poll() is not None:
                    raise RuntimeError((tmp / 'openocd.log').read_text())
                debug_output = subprocess.check_output([gdb, '-q', '-batch', '-x', str(commands), str(elf)],
                               text=True, stderr=subprocess.STDOUT, timeout=a.timeout)
                print(debug_output, end='')
            finally:
                server.terminate()
                server.wait(timeout=10)
        data = raw.read_bytes()
    status, code, hz, count, overhead, used = struct.unpack_from('<6I', data)
    if status != 2 or code or count > 512 or used >= 1023:
        raise SystemExit(f'incomplete/failed fixture: status={status}, exit={code}, n={count}')
    cycles = struct.unpack_from(f'<{count}I', data, 24)
    log = data[24 + 512 * 4:][:used].decode()
    groups, offset = {}, 0
    for name, n in re.findall(r'^([^#\s]+) (\d+)$', log, re.M):
        n = int(n)
        groups[name] = list(cycles[offset:offset+n])
        offset += n
    if offset != count or any(not v for v in groups.values()):
        raise SystemExit('log and sample counts disagree')
    comment = subprocess.check_output(['arm-none-eabi-readelf', '-p', '.comment', str(elf)], text=True)
    switches = subprocess.check_output(['arm-none-eabi-readelf', '-p', '.GCC.command.line', str(elf)], text=True)
    if not re.search(r'(?<!\S)-Os(?!\S)', switches):
        raise SystemExit('firmware has no recorded -Os: do not compare against the optimized model')
    registers = {name: int(value) for name, value in re.findall(r'^ITTY_(ID|ACR|CFGR|CCR) (\d+)$', debug_output, re.M)}
    expected_hz = {'m3': 32000000, 'm4f': 100000000, 'm4f_f446': 100000000,
                   'm7_h750': 64000000}.get(a.env)
    if expected_hz is not None and hz != expected_hz:
        raise SystemExit(f'clock mismatch: measured configuration reports {hz}, expected {expected_hz}')
    if m7 or a.env in ('m4f', 'm4f_f446'):
        fpu = 'fpv5-d16' if m7 else 'fpv4-sp-d16'
        if '-mfloat-abi=hard' not in switches or f'-mfpu={fpu}' not in switches:
            raise SystemExit('firmware float ABI/FPU does not match the model; refusing to publish')
    result = dict(registers=registers, environment=a.env, clock_hz=hz, overhead_cycles=overhead,
                  overhead_subtracted=False, groups=groups, log=log,
                  elf_sha256=hashlib.sha256(elf.read_bytes()).hexdigest(),
                  compiler_comment=comment.strip(), compiler_switches=switches.strip())
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2) + '\n')
    print(log, end='')
    print(f'Wrote {a.output}: {hz} Hz, {count} samples, empty marker {overhead} cycles')


if __name__ == '__main__':
    main()
