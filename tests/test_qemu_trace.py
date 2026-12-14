"""QEMU can log a TB that its execution prologue subsequently rejects."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'harness'))
from qemu_trace import instruction_pcs


def trace(host, pc):
    return f'Trace 0: 0x{host:x} [00800400/{pc:016x}/00000010/ff020201] compute\n'


class TextTraceTests(unittest.TestCase):
    def test_rejected_block_is_not_counted(self):
        lines = [trace(0x5480, 0xc0),
                 'Stopped execution of TB chain before 0x5480 [00000000000000c0] compute\n',
                 trace(0x5480, 0xc0), trace(0x5600, 0xc2)]
        self.assertEqual(list(instruction_pcs(lines)), [0xc0, 0xc2])

    def test_real_repeated_pcs_are_preserved(self):
        self.assertEqual(list(instruction_pcs([trace(1, 0xc0), trace(1, 0xc0)])), [0xc0, 0xc0])

    def test_rejection_at_end(self):
        self.assertEqual(list(instruction_pcs([trace(1, 0xc0),
            'Stopped execution of TB chain before 0x1 [00000000000000c0] compute\n'])), [])

    def test_mismatched_block_is_an_error(self):
        with self.assertRaises(ValueError):
            list(instruction_pcs([trace(1, 0xc0),
                'Stopped execution of TB chain before 0x2 [00000000000000c0] compute\n']))


if __name__ == '__main__':
    unittest.main()
