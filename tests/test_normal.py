"""Check board guards, capture bounds, and explicit ownership without hardware."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'harness/device'))
import capture_suite
import normal
from sweep import dap_id, openocd_command


class NormalTests(unittest.TestCase):
    def test_f103_guard_precedes_flash_and_clock_is_checked(self):
        with patch.object(capture_suite, 'run_gdb') as run:
            capture_suite.flash(Path('/firmware.elf'), Path('/flash'), 'f103')
        script = run.call_args.args[0]
        self.assertLess(script.index('!= 1040'), script.index('flash write_image erase'))
        audit = '\n'.join(capture_suite.check_audit(36, 'f103'))
        self.assertIn('bench_results.clock_hz != 8000000', audit)
        self.assertNotIn('0x30000', audit)

    def test_capacity_is_checked_before_connecting(self):
        with patch.object(capture_suite, 'run_gdb') as run:
            with self.assertRaises(ValueError):
                capture_suite.normal_runs(Path('/out'), Path('/elf'), None, 4, 5, 3)
        run.assert_not_called()

    def test_dap_override_precedes_target_config(self):
        command = openocd_command('f103', dap_id('0x2ba01477'))
        self.assertLess(command.index('set CPUTAPID 0x2ba01477'), command.index('target/stm32f1x.cfg'))
        self.assertNotIn('CPUTAPID', ' '.join(openocd_command('f103')))
        for value in ('-1', '0x100000000'):
            with self.assertRaises(ValueError):
                dap_id(value)

    def exercise_capture(self, failure=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            elf = root/'input.elf'; elf.write_bytes(b'ELF snapshot')
            output = root/'capture'
            process = Mock(); process.poll.return_value = None
            image = SimpleNamespace(path=elf, names={'device_done': 0x8000100})
            argv = ['normal.py', str(elf), '--board', 'f103', '--count', '36',
                    '--flash', '--output', str(output)]
            with patch.object(sys, 'argv', argv), patch.object(normal, 'Image', return_value=image), \
                 patch.object(normal.subprocess, 'check_output', return_value='disassembly'), \
                 patch.object(normal.subprocess, 'Popen', return_value=process), \
                 patch.object(normal.time, 'sleep'), patch.object(normal, 'run_gdb') as gdb, \
                 patch.object(normal, 'flash', side_effect=RuntimeError('USB failure') if failure else None) as flash, \
                 patch.object(normal, 'normal_runs', return_value=[{}, {}, {}]):
                if failure:
                    with self.assertRaisesRegex(RuntimeError, 'USB failure'):
                        normal.main()
                else:
                    normal.main()
                flash.assert_called_once()
                self.assertNotIn('dump binary memory', gdb.call_args.args[0])
            process.terminate.assert_called_once()
            self.assertFalse((output/'original-flash.bin').exists())
            plan = json.loads((output/'plan.json').read_text())
            self.assertEqual(plan['status'], 'failed' if failure else 'complete')
            self.assertEqual((output/'firmware.elf').read_bytes(), elf.read_bytes())
            if failure:
                self.assertEqual(plan['error'], 'USB failure')

    def test_flash_does_not_backup_or_restore(self):
        self.exercise_capture()

    def test_failure_retains_capture_and_stops_server_without_restore(self):
        self.exercise_capture(failure=True)


if __name__ == '__main__':
    unittest.main()
