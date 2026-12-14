"""Check step correction and observed function-return accounting."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'harness/device'))
import step_report
from step_report import build_report, function_times, is_call, render_html, validate_stops


class Image:
    symbols = {0x100: ['caller'], 0x200: ['a'], 0x300: ['b']}
    insns = {0x100: dict(size=2, mnemonic='bl', operands='200 <a>'),
             0x102: dict(size=2, mnemonic='nop', operands=''),
             0x200: dict(size=2, mnemonic='nop', operands=''),
             0x202: dict(size=2, mnemonic='bl', operands='300 <b>'),
             0x204: dict(size=2, mnemonic='pop', operands='{pc}'),
             0x300: dict(size=2, mnemonic='nop', operands=''),
             0x302: dict(size=2, mnemonic='bx', operands='lr')}

    def owner(self, pc):
        return max(p for p in self.symbols if p <= pc)

    def label(self, pc):
        return self.symbols[self.owner(pc)][0]


def stops(pcs, counters, run=0):
    return [dict(run=run, index=i, pc=pc, cyccnt=counter, cycles=(counter-counters[0]) & 0xffffffff,
                 kind='begin' if i == 0 else 'end' if i == len(pcs)-1 else 'instruction',
                 previous_pc=pcs[i-1] if i else None,
                 step_cycles=(counter-counters[i-1]) & 0xffffffff if i else None)
            for i, (pc, counter) in enumerate(zip(pcs, counters))]


class StepReportTests(unittest.TestCase):
    def test_cli_defaults_to_raw_costs(self):
        class SnapshotImage(Image):
            def __init__(self, path):
                self.path = path

        with tempfile.TemporaryDirectory() as tmp:
            collection, output = Path(tmp)/'capture', Path(tmp)/'report'
            collection.mkdir()
            elf = collection/'firmware.elf'
            elf.write_bytes(b'firmware snapshot')
            plan = dict(completed_runs=1, begin=0x100, end=0x200, board='f103',
                        sample=0, elf_sha256=step_report.sha256(elf))
            (collection/'plan.json').write_text(json.dumps(plan))
            (collection/'steps.jsonl').write_text(''.join(
                json.dumps(row)+'\n' for row in stops([0x100, 0x200], [0, 10])))
            argv = ['step_report.py', str(collection), '--output', str(output)]
            with patch.object(sys, 'argv', argv), patch.object(step_report, 'Image', SnapshotImage), \
                 redirect_stdout(io.StringIO()):
                step_report.main()
            report = json.loads((output/'report.json').read_text())
            self.assertEqual(report['subtract'], 0)
            self.assertEqual(report['rows'][0]['corrected'], [10])
            self.assertEqual(report['totals'][0]['corrected'], 10)

    def test_nested_entry_exit_times_and_exclusive_accounting(self):
        trace = stops([0x100, 0x200, 0x202, 0x300, 0x302, 0x204, 0x102],
                      [0, 10, 22, 35, 47, 61, 77])
        child, parent = function_times(trace, Image())
        self.assertEqual((child['symbol'], child['raw'], child['steps']), ('b', 26, 2))
        self.assertEqual((parent['symbol'], parent['raw'], parent['steps']), ('a', 67, 5))
        self.assertEqual((parent['exclusive_raw'], parent['exclusive_steps']), (41, 3))
        self.assertEqual(parent['exclusive_raw']+child['raw'], parent['raw'])

    def test_local_bl_can_return_directly_to_outer_caller(self):
        # libgcc uses this pattern for special-case exits from FP helpers.
        image = Image()
        image.insns = dict(image.insns)
        image.insns[0x200] = dict(size=2, mnemonic='bleq', operands='204 <a+4>')
        trace = stops([0x100, 0x200, 0x204, 0x102], [0, 10, 20, 30])
        frames = function_times(trace, image)
        self.assertEqual(len(frames), 1)
        self.assertEqual((frames[0]['symbol'], frames[0]['raw'], frames[0]['steps']), ('a', 20, 2))

    def test_tail_call_closes_both_frames_at_shared_return(self):
        image = Image()
        image.insns = dict(image.insns)
        image.insns[0x200] = dict(size=2, mnemonic='b.w', operands='300 <b>')
        trace = stops([0x100, 0x200, 0x300, 0x302, 0x102], [0, 10, 20, 30, 40])
        child, parent = function_times(trace, image)
        self.assertTrue(child['tail'])
        self.assertEqual((child['raw'], parent['raw']), (20, 30))
        self.assertEqual(parent['exclusive_raw'], 10)

    def test_unobserved_return_is_not_invented(self):
        trace = stops([0x100, 0x200, 0x202], [0, 10, 20])
        self.assertEqual(function_times(trace, Image()), [])
        self.assertFalse(is_call('ble'))
        self.assertTrue(is_call('bleq'))
        image = Image()
        image.insns = dict(image.insns)
        image.insns[0x100] = dict(size=2, mnemonic='bleq', operands='200 <a>')
        self.assertEqual(function_times(stops([0x100, 0x102], [0, 12]), image), [])

    def test_subtraction_is_per_step_and_not_clamped(self):
        trace = stops([0x100, 0x200, 0x202], [0, 10, 22])
        result = build_report({0: trace}, Image(), subtract=11)
        self.assertEqual([r['corrected'] for r in result['rows']], [[-1], [1]])
        self.assertEqual(result['totals'][0]['corrected'], 0)
        with self.assertRaisesRegex(ValueError, 'different PC sequence'):
            build_report({0: trace, 1: stops([0x100, 0x300], [0, 12], run=1)}, Image(), subtract=11)

    def test_stop_validation_handles_wrap_and_rejects_wrong_delta(self):
        trace = stops([0x100, 0x200], [0xfffffffe, 10])
        validate_stops(trace, 0, 0x100, 0x200)
        trace[-1]['step_cycles'] += 1
        with self.assertRaisesRegex(ValueError, 'inconsistent step transition'):
            validate_stops(trace, 0, 0x100, 0x200)

    def test_html_escapes_input_and_labels_the_assumption(self):
        value = '</script><script>bad()</script>'
        result = render_html(dict(label=value))
        self.assertNotIn(value, result)
        self.assertIn('assumption, not a calibration', result)
        self.assertIn('Hardware', result)


if __name__ == '__main__':
    unittest.main()
