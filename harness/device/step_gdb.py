"""Run one GDB instruction-step experiment; the driver selects the input first."""
import json
import os
from pathlib import Path
import time


CYCCNT = 0xe0001004
DWT_CTRL = 0xe0001000


def collect(gdb, config):
    inferior = gdb.selected_inferior()

    def read32(address):
        return int.from_bytes(inferior.read_memory(address, 4), 'little')

    if not read32(DWT_CTRL) & 1:
        raise RuntimeError('DWT CYCCNT is not enabled')
    before = read32(CYCCNT)
    time.sleep(config['halt_check_seconds'])
    after = read32(CYCCNT)
    halt = dict(run=config['run'], before=before, after=after,
                seconds=config['halt_check_seconds'], stationary=before == after)
    Path(config['halt_log']).write_text(json.dumps(halt, indent=2)+'\n')
    if before != after:
        raise RuntimeError('CYCCNT advances while halted; step deltas would include host time')
    origin, previous_pc, previous_counter = after, None, None
    with Path(config['steps']).open('a') as stream:
        try:
            for index in range(config['max_steps']+1):
                pc = int(gdb.parse_and_eval('$pc')) & ~1
                counter = read32(CYCCNT)
                kind = ('begin' if index == 0 else 'end' if pc == config['end']
                        else 'early-exit' if pc == config['done'] else 'instruction')
                record = dict(run=config['run'], index=index, kind=kind, pc=pc,
                              cyccnt=counter, cycles=(counter-origin) & 0xffffffff,
                              previous_pc=previous_pc,
                              step_cycles=None if previous_counter is None
                              else (counter-previous_counter) & 0xffffffff)
                stream.write(json.dumps(record)+'\n')
                stream.flush()
                if index % 128 == 0:
                    os.fsync(stream.fileno())
                if index == 0 and pc != config['begin']:
                    raise RuntimeError('first step stop is not the selected begin marker')
                if pc == config['end']:
                    if not index:
                        raise RuntimeError('begin and end must be distinct')
                    print(f"STEP_DONE {config['run']} {index} {record['cycles']}")
                    return record
                if pc == config['done']:
                    raise RuntimeError('fixture exited before the end marker')
                if index == config['max_steps']:
                    raise RuntimeError('maximum instruction-step count reached')
                previous_pc, previous_counter = pc, counter
                # Record the resulting PC rather than assuming stepi always
                # advances by one static instruction (IT blocks can differ).
                gdb.execute('stepi', to_string=True)
        finally:
            stream.flush()
            os.fsync(stream.fileno())
