"""Exercise the GDB step loop without attaching to a target."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


DEVICE = Path(__file__).resolve().parents[1]/'harness/device'
sys.path.insert(0, str(DEVICE))
from step import gdb_script, write_listing
SPEC = importlib.util.spec_from_file_location('step_gdb', DEVICE/'step_gdb.py')
loop = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(loop)


class FakeGdb:
    def __init__(self, pcs, counters):
        self.pcs, self.counters, self.position = pcs, counters, 0
        self.commands = []
        self.enabled = True

    def selected_inferior(self):
        return self

    def read_memory(self, address, length):
        value = int(self.enabled) if address == loop.DWT_CTRL else self.counters[self.position]
        return memoryview(value.to_bytes(length, 'little'))

    def parse_and_eval(self, expression):
        assert expression == '$pc'
        return self.pcs[self.position]

    def execute(self, command, to_string):
        self.commands.append(command)
        self.position += 1


class StepTests(unittest.TestCase):
    def config(self, output, max_steps=10):
        return dict(run=0, begin=0x100, end=0x300, done=0x400, max_steps=max_steps,
                    steps=str(output/'steps.jsonl'), halt_log=str(output/'halt.json'), halt_check_seconds=0.1)

    def test_every_delta_belongs_to_previous_pc_and_wraps(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(loop.time, 'sleep'):
            output = Path(tmp)
            gdb = FakeGdb([0x100, 0x200, 0x300], [0xfffffffe, 4, 20])
            with mock.patch('builtins.print'):
                result = loop.collect(gdb, self.config(output))
            rows = [json.loads(line) for line in (output/'steps.jsonl').read_text().splitlines()]
            self.assertEqual([r['step_cycles'] for r in rows], [None, 6, 16])
            self.assertEqual([r['previous_pc'] for r in rows], [None, 0x100, 0x200])
            self.assertEqual([r['kind'] for r in rows], ['begin', 'instruction', 'end'])
            self.assertEqual(result['cycles'], 22)
            self.assertEqual(gdb.commands, ['stepi', 'stepi'])
            self.assertTrue(json.loads((output/'halt.json').read_text())['stationary'])

    def test_early_exit_preserves_partial_log(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(loop.time, 'sleep'):
            output = Path(tmp)
            with self.assertRaisesRegex(RuntimeError, 'exited before'):
                loop.collect(FakeGdb([0x100, 0x400], [100, 120]), self.config(output))
            rows = [json.loads(line) for line in (output/'steps.jsonl').read_text().splitlines()]
            self.assertEqual(rows[-1]['kind'], 'early-exit')

    def test_step_count_is_bounded(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(loop.time, 'sleep'):
            output = Path(tmp)
            gdb = FakeGdb([0x100, 0x200, 0x200], [100, 120, 140])
            with self.assertRaisesRegex(RuntimeError, 'maximum instruction-step'):
                loop.collect(gdb, self.config(output, max_steps=2))
            self.assertEqual(len(gdb.commands), 2)
            self.assertEqual(len((output/'steps.jsonl').read_text().splitlines()), 3)

    def test_counter_must_stop_during_halt(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            gdb = FakeGdb([0x100, 0x200], [100, 101])
            with mock.patch.object(loop.time, 'sleep', side_effect=lambda _: setattr(gdb, 'position', 1)):
                with self.assertRaisesRegex(RuntimeError, 'advances while halted'):
                    loop.collect(gdb, self.config(output))
            self.assertFalse(json.loads((output/'halt.json').read_text())['stationary'])
            self.assertEqual(gdb.commands, [])

    def test_counter_must_be_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            gdb = FakeGdb([0x100], [0])
            gdb.enabled = False
            with self.assertRaisesRegex(RuntimeError, 'not enabled'):
                loop.collect(gdb, self.config(Path(tmp)))

    def test_script_removes_all_breakpoints_before_stepping(self):
        script = gdb_script(Path('/firmware.elf'), Path('/output'), 0x8000100, 0x8000200,
                            0x8000300, 'h750', 3, 0, 100)
        self.assertIn('0x5c001000', script)
        self.assertIn('ignore 1 3', script)
        self.assertIn('verify_image', script)
        self.assertLess(script.index('delete breakpoints'), script.index('collect(gdb,'))
        self.assertNotIn('hbreak', script.split('delete breakpoints')[1])
        self.assertIn('import _gdb as gdb', script)

    def test_l431_script_checks_l4_id_before_verifying_image(self):
        script = gdb_script(Path('/firmware.elf'), Path('/output'), 0x8000100, 0x8000200,
                            0x8000300, 'l431', 0, 0, 100)
        guard = 'if (*(unsigned int *)0xe0042000 & 0xfff) != 1077'
        self.assertIn(guard, script)
        self.assertLess(script.index(guard), script.index('verify_image'))
        self.assertNotIn('0x5c001000', script)

    def test_listing_attributes_time_to_executed_instruction(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            (output/'disassembly.txt').write_text(' 100: bf00 nop\n')
            (output/'steps.jsonl').write_text(json.dumps(dict(run=0, index=1, pc=0x102,
                cyccnt=20, cycles=10, previous_pc=0x100, step_cycles=10, kind='end'))+'\n')
            write_listing(output)
            text = (output/'steps.tsv').read_text()
            self.assertIn('previous_instruction', text)
            self.assertIn('0x100\t10\tnop', text)


if __name__ == '__main__':
    unittest.main()
