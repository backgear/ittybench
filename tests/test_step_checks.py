"""Check the controlled L431 experiment's scripts without touching hardware."""
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'harness/device'))
from step_checks import audit, clock_guard, control_script, function_bytes


class CheckScriptTests(unittest.TestCase):
    def test_repeated_controls_use_current_breakpoint_number(self):
        image = SimpleNamespace(names=dict(mark_begin=0x8000100, mark_end=0x8000200, device_done=0x8000300))
        script = control_script(image, Path('/image.elf'), 3, 90, 3, 80000000, 0x704)
        self.assertEqual(script.count('ignore $bpnum 3'), 3)
        self.assertNotIn('ignore 1 ', script)
        self.assertEqual(script.count('set $origin'), 3)
        self.assertEqual(script.count('monitor reset halt'), 3)
        self.assertEqual(script.count('check_values[3] != 90'), 3)
        self.assertEqual(script.count('bench_results.exit_code != 0'), 3)

    def test_guard_checks_clock_and_all_flash_acceleration_bits(self):
        guard = '\n'.join(clock_guard(16000000, 0))
        self.assertIn('SystemCoreClock != 16000000', guard)
        self.assertIn('bench_results.clock_hz != 16000000', guard)
        self.assertIn('0x40022000 & 0x707) != 0', guard)

    def test_audit_checks_selected_value_and_complete_program_exit(self):
        commands = '\n'.join(audit(7, 90, 2, 0x8000300))
        self.assertIn('check_values[7] != 90', commands)
        self.assertIn('hbreak *0x8000300', commands)
        self.assertIn('bench_results.status != 2', commands)
        self.assertIn('bench_results.exit_code != 0', commands)

    def test_ram_function_bytes_use_vma_not_flash_load_address(self):
        data = bytearray(256)
        data[:6] = b'\x7fELF\x01\x01'
        struct.pack_into('<I', data, 28, 52)
        struct.pack_into('<HH', data, 42, 32, 1)
        struct.pack_into('<8I', data, 52, 1, 128, 0x20000000, 0x8001000, 16, 16, 7, 4)
        data[132:136] = b'\x00\x20\x70\x47'
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp)/'firmware.elf'; elf.write_bytes(data)
            self.assertEqual(function_bytes(elf, 0x20000004, 4), b'\x00\x20\x70\x47')
            with self.assertRaisesRegex(ValueError, 'loadable'):
                function_bytes(elf, 0x8001004, 4)


if __name__ == '__main__':
    unittest.main()
