"""Check the live-checkout fixture without needing QEMU or an Arm compiler."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / 'examples/klipper'


def load(name):
    spec = importlib.util.spec_from_file_location('klipper_' + name, EXAMPLE / (name+'.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StreamTests(unittest.TestCase):
    def test_expand_acceleration_and_reversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p/'host').mkdir()
            (p/'planner.json').write_text(json.dumps([
                dict(name='test', steps=[5, 0, 0], final=[1, 0, 0])]))
            (p/'host/benchmark.out').write_text(
                '# CMD 0 0 2 1 0 0\n# CMD 0 0 1 100 3 10\n'
                '# CMD 0 0 2 0 0 0\n# CMD 0 0 1 200 2 -20\n')
            load('streams').generate(p)
            text = (p/'streams.h').read_text()
            self.assertIn('72000100,72000210,72000330,72000530,72000710', text)
            self.assertIn('1,2,3,2,1', text)
            (p/'planner.json').write_text(json.dumps([
                dict(name='test', steps=[6, 0, 0], final=[1, 0, 0])]))
            with self.assertRaises(AssertionError):
                load('streams').generate(p)


KLIPPER = Path(os.environ.get('KLIPPER_ROOT', Path.home() / 'klipper')).resolve()


@unittest.skipUnless((KLIPPER/'klippy/toolhead.py').exists() and shutil.which('gcc'),
                     'requires a Klipper checkout and host gcc')
class NativePipelineTests(unittest.TestCase):
    def test_planner_helpers_and_message_expansion(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            load('prepare').prepare(KLIPPER, out)
            planner = json.loads((out/'planner.json').read_text())
            self.assertEqual([s['name'] for s in planner], ['square', 'serpentine', 'short_xyz'])
            self.assertTrue(any(m[2] > 0 for s in planner for m in s['moves']))
            self.assertTrue(any(abs(m[2]) < 1e-12 for s in planner for m in s['moves']))
            stub = out/'semi.c'
            stub.write_text('#include <stdio.h>\n#include <stdlib.h>\n'
                            'void semi_puts(const char *s) { fputs(s, stdout); }\n'
                            'void semi_exit(int c) { exit(c); }\n')
            helper = KLIPPER/'klippy/chelper'
            sources = [helper/(s+'.c') for s in
                       ('trapq', 'itersolve', 'kin_cartesian', 'stepcompress', 'msgblock')]
            subprocess.run(['gcc', '-O2', '-I'+str(helper), '-I'+str(out),
                            str(EXAMPLE/'host.c'), str(stub), *map(str, sources),
                            '-lm', '-o', str(out/'host-native')], check=True, capture_output=True)
            result = subprocess.run([str(out/'host-native')], check=True, capture_output=True, text=True)
            self.assertIn('# klipper host audits passed', result.stdout)
            (out/'host').mkdir()
            (out/'host/benchmark.out').write_text(result.stdout)
            load('streams').generate(out)
            self.assertTrue((out/'streams.h').stat().st_size > 1000)


if __name__ == '__main__':
    unittest.main()
