"""Check capture scripts and bulk result decoding without connecting hardware."""
import json
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'harness/device'))
import capture_suite


class CaptureSuiteTests(unittest.TestCase):
    def test_h723_guard_precedes_flash_segment_write(self):
        with patch.object(capture_suite, 'run_gdb') as run:
            capture_suite.flash(Path('/firmware.elf'), Path('/flash'))
        script = run.call_args.args[0]
        self.assertLess(script.index('!= 1155'), script.index('flash write_image erase'))
        self.assertIn('monitor verify_image {/firmware.elf}', script)
        self.assertNotIn('\nload\n', script)

    def test_audit_requires_complete_fixture_clock_and_caches(self):
        commands = '\n'.join(capture_suite.check_audit(1992))
        self.assertIn('bench_results.count != 1992', commands)
        self.assertIn('bench_results.status != 2', commands)
        self.assertIn('bench_results.exit_code != 0', commands)
        self.assertIn('64000000', commands)
        self.assertIn('0x30000', commands)

    def test_decode_raw_bulk_results_and_groups(self):
        def fake_gdb(script, elf, prefix):
            self.assertIn('$dump_start $dump_end', script)
            self.assertNotIn('(char *)&bench_results', script)
            self.assertEqual(script.count('monitor reset halt'), 3)
            log = b'example 2\n# audits passed\n'
            for run in range(2):
                header = struct.pack('<6I', 2, 0, 64000000, 2, 9, len(log))
                data = struct.pack('<4I', 30, 40, 0, 0)
                (prefix.parent/f'normal-{run:03d}.bin').write_bytes(header+data+log.ljust(1024,b'\0'))
            return ''
        with tempfile.TemporaryDirectory() as tmp, patch.object(capture_suite, 'run_gdb', fake_gdb):
            folder = Path(tmp)
            data = capture_suite.normal_runs(folder, Path('/firmware.elf'),
                SimpleNamespace(names={'device_done': 0x8000100}), 4, 2, 2)
            self.assertEqual(data[0]['cycles'], [30, 40])
            self.assertEqual(data[0]['overhead_cycles'], 9)
            self.assertFalse(data[0]['overhead_subtracted'])
            self.assertEqual(data[0]['groups'], [dict(name='example',start=0,count=2)])
            self.assertEqual(json.loads((folder/'normal.json').read_text())['runs'], data)


if __name__ == '__main__':
    unittest.main()
